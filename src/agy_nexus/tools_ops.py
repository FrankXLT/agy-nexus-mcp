#!/usr/bin/env python3
"""agy_nexus.tools_ops — Lease-Only Background Monitor, Telemetry Stats & 4-Layer Inventory Tools."""
from __future__ import annotations
import copy, json, re, sqlite3, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import agy_nexus.config as cfg
from agy_nexus.bg_api_runner import collect_background_api_jobs, dispatch_background_api_run
from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE, AGY_GITLAB_DIR, AGY_PRESENCE_DIR, READONLY_ANNOTATIONS, TTL_SECONDS, _compact_json, mcp
from agy_nexus.dual_leases import is_discovery_lease, scope_satisfies
from agy_nexus.hygiene import MAX_DIFF_CHARS, MAX_FILE_CHARS, MAX_FILES_PER_CALL, MAX_TOTAL_FILE_CHARS, MAX_TRANSCRIPT_TURNS, MODULAR_HYGIENE_STANDARDS, _summarize_jsonl_line, compact_payload_to_wire_budget, parse_inline_line_spec, scrub_nxl_tokens, slice_file_content, within_wire_budget
from agy_nexus.inventory import CUSTOMIZATION_SCOPE_POLICY, collect_agents_inventory, collect_plugin_bundles_summary, collect_rules_inventory, collect_skills_inventory, evaluate_session_customization_scope, resolve_customization_file
from agy_nexus.lease_policy import canonical_project_matches, filter_tickets_to_project, lease_error_payload, lease_required_json, require_mcp_lease, resolve_job_for_lease, scope_tree_bundle
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.run_advisor import attach_checkin_advice
from agy_nexus.search import _get_configured_mcp_servers
from agy_nexus.session_leases import resolve_conv_project_and_workspace, resolve_session_identifier_readonly
from agy_nexus.session_tree import build_project_session_tree
from agy_nexus.sessions import _load_projects_map
from agy_nexus.stats import build_nexus_stats_bundle, extract_pending_approval, get_live_quota_and_pool_status, get_wire_telemetry_summary
from agy_nexus.workflows import export_notebook_bundle

_ORIG_AGY_CONFIG_DIR, _ORIG_AGY_BG_DIR = AGY_CONFIG_DIR, AGY_BG_DIR


def _eff_bg() -> Path: return AGY_BG_DIR if AGY_BG_DIR != _ORIG_AGY_BG_DIR else cfg.AGY_BG_DIR


def _compact_usage_calibrator(uc: dict[str, Any]) -> dict[str, Any]:
    """Return wire-tight usage_calibrator summary without heavy projection samples or per-session arrays."""
    alerts = [{"code": a.get("code"), "severity": a.get("severity"), "summary": a.get("summary"), "replacements": a.get("replacements") or []} for a in (uc.get("alerts") or []) if isinstance(a, dict)]
    out: dict[str, Any] = {"schema_version": uc.get("schema_version", 1), "clean_seam_steps": uc.get("clean_seam_steps", 320), "alert_count": int(uc.get("alert_count", len(alerts)))}
    if alerts: out["alerts"] = alerts
    for k in ("standard_rate_comparison", "fleet_session_averages", "quota_projection"):
        if isinstance(val := uc.get(k), dict):
            copied = copy.deepcopy(val)
            if k == "quota_projection" and isinstance(copied.get("windows"), dict):
                copied["windows"] = {wk: ({f_k: f_v for f_k, f_v in wv.items() if f_k != "closed_cycles"} if isinstance(wv, dict) else wv) for wk, wv in copied["windows"].items()}
            elif k == "fleet_session_averages":
                copied = {fk: fv for fk, fv in copied.items() if not isinstance(fv, list) and fk not in ("per_session_rework", "rework_sessions", "session_rework", "session_rows", "sessions")}
            out[k] = copied
    return out


def _collect_calibrator_alerts(quota_status: dict[str, Any], model_usage_vs_target: Any = None, *, compact: bool = False) -> list[dict[str, Any]]:
    from agy_nexus.ascii_models import _fetch_ls_live_configs
    from agy_nexus.usage_calibrator import evaluate_calibrator_alerts
    eff_cfg = AGY_CONFIG_DIR if AGY_CONFIG_DIR != _ORIG_AGY_CONFIG_DIR else cfg.AGY_CONFIG_DIR
    alerts = evaluate_calibrator_alerts(quota_and_pools=quota_status, config_dir=eff_cfg, ls_configs=_fetch_ls_live_configs(bg_dir=_eff_bg()), model_usage_vs_target=model_usage_vs_target)
    if not compact: return alerts
    return [{"code": a.get("code"), "severity": a.get("severity"), "title": a.get("title"), "summary": a.get("summary"), "replacements": a.get("replacements") or [], "cycle_key": a.get("cycle_key")} for a in alerts if isinstance(a, dict)]


def _compact_quota_for_mcp(qp: Any) -> Any:
    return {k: v for k, v in qp.items() if k not in ("burndown", "pacer_summary")} if isinstance(qp, dict) else qp


def _compact_session_tree_payload(out_payload: dict[str, Any], max_bytes: int = 17500) -> str:
    """Guarantee get_session_tree inner + escaped JSON stays strictly within wire budget."""
    if "quota_and_pools" in out_payload: out_payload["quota_and_pools"] = _compact_quota_for_mcp(out_payload["quota_and_pools"])
    out_s = _compact_json(out_payload)
    if within_wire_budget(out_s, max_raw_bytes=max_bytes, max_escaped_bytes=19600): return out_s
    rt = out_payload.get("routing_telemetry")
    if isinstance(rt, dict) and isinstance(rt.get("slots"), list): rt["slots"] = rt["slots"][:5]
    out_payload.pop("projects", None)
    if isinstance(out_payload.get("usage_calibrator"), dict): out_payload["usage_calibrator"] = _compact_usage_calibrator(out_payload["usage_calibrator"])
    if isinstance(out_payload.get("billing_comparison"), dict): out_payload["billing_comparison"] = {k: v for k, v in out_payload["billing_comparison"].items() if k != "tiers"}
    out_s = _compact_json(out_payload)
    if within_wire_budget(out_s, max_raw_bytes=max_bytes, max_escaped_bytes=19600): return out_s
    if isinstance(rt, dict) and isinstance(rt.get("slots"), list): rt["slots"] = []
    qp = out_payload.get("quota_and_pools")
    if isinstance(qp, dict) and isinstance(qp.get("recent_quota_events"), list): qp["recent_quota_events"] = qp["recent_quota_events"][-2:]
    for trim_k in ("billing_comparison", "usage_calibrator"): out_payload.pop(trim_k, None)
    out_s = _compact_json(out_payload)
    if not within_wire_budget(out_s, max_raw_bytes=max_bytes, max_escaped_bytes=19600) and isinstance(out_payload.get("ascii_tree"), str):
        suffix = "\n... [compacted for <20KB wire ceiling — pass project_filter='<name>' or limit=5]"
        lines = out_payload["ascii_tree"].splitlines()
        while not within_wire_budget(out_s, max_raw_bytes=max_bytes, max_escaped_bytes=19600) and len(lines) > 6:
            lines = lines[: max(6, len(lines) - max(1, len(lines) // 4))]
            out_payload["ascii_tree"] = "\n".join(lines) + suffix
            out_s = _compact_json(out_payload)
    return compact_payload_to_wire_budget(out_payload, serializer=_compact_json, max_raw_bytes=max_bytes, max_escaped_bytes=19600)


def _scrub_unmounted_tree(tree: dict[str, Any]) -> dict[str, Any]:
    """Strip brain-derived task_preview and transcript pending_approval from unmounted trees."""
    sess_lists = [p.get("sessions") for p in (tree.get("projects") or ()) if isinstance(p, dict)]
    sess_lists.append(tree.get("other_running_sessions"))
    for sl in sess_lists:
        for s in sl or ():
            if isinstance(s, dict): s.pop("task_preview", None); s.pop("pending_approval", None)
    return tree


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def get_session_tree(
    active_only: bool = False, project_filter: str = "", limit: int = 25,
    include_stats: bool = False, period: str = "last_90d", style: str = "default",
    lease_token: str = "", spoken_passphrase: str = "",
) -> str:
    """Scoped session tree & stats."""
    ok, err_json, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_eff_bg(), caller_project="", touch=True, allow_discovery=True)
    if not ok or not lease: return err_json or lease_required_json()
    is_disc = is_discovery_lease(lease)
    if bool(include_stats) and is_disc and not bool(lease.get("standing")):
        return lease_error_payload("LEASE_NOT_MOUNTED", "Unpinned discovery lease active. Mount a target session with load_session_into_gemini or unlock_sessions(lease_token=..., target_project=...) before querying stats.")
    lease_pid, lease_pname = ("" if is_disc else str(lease.get("project_id") or "")), str(lease.get("project_name") or "")
    if not is_disc and project_filter.strip() and not canonical_project_matches(project_filter.strip(), lease_pid, lease_pname):
        return lease_error_payload("LEASE_SCOPE_MISMATCH", f"caller_project {project_filter.strip()!r} does not match lease project {lease_pname or lease_pid!r}.")
    eff_lim = min(limit, 12) if include_stats else limit
    raw_tree = build_project_session_tree(active_only=active_only, project_filter=(project_filter if is_disc else lease_pid), limit=eff_lim, bg_dir=_eff_bg(), include_details=(not is_disc))
    tree_bundle = _scrub_unmounted_tree(raw_tree) if is_disc else scope_tree_bundle(raw_tree, lease_pid)
    stats_extra: dict[str, Any] = {}
    if include_stats:
        tree_projs = raw_tree.get("projects") or []
        stats_pid = (str(tree_projs[0].get("project_id") or "") if (is_disc and project_filter.strip() and len(tree_projs) == 1) else (project_filter.strip() if is_disc else lease_pid))
        bundle = build_nexus_stats_bundle(data_dir=AGY_DATA_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, config_dir=AGY_CONFIG_DIR, bg_dir=_eff_bg(), period=period, style=style, project_id=stats_pid)
        period_obj = bundle.get("period") if isinstance(bundle.get("period"), dict) else {}
        stats_extra = {
            "period_key": bundle.get("period_key") or period_obj.get("key"), "ascii_mobile_report": bundle.get("ascii_mobile_report"),
            "totals": bundle.get("totals") or bundle.get("kpis") or bundle.get("summary"), "quota_and_pools": _compact_quota_for_mcp(bundle.get("quota_and_pools")),
        }
        if isinstance(bundle.get("usage_calibrator"), dict): stats_extra["usage_calibrator"] = _compact_usage_calibrator(bundle["usage_calibrator"])
    tree_msg = "Display ascii_mobile_report inside a fenced ```text block first (plus ascii_tree if hierarchy was requested). " if include_stats else "Display ascii_tree inside a fenced ```text block; refer to sessions by project name + short #ticket in prose (keep 36-char UUIDs strictly inside hidden query attrs). "
    follow_msg = "Discovery mode (unmounted): pick a session and call `load_session_into_gemini(session_identifier=..., lease_token=...)` or `unlock_sessions(lease_token=..., target_session=...)` to mount its 1:1 project lane." if is_disc else "Sequential read-only follow-up calls (e.g. load_session_into_gemini or ask_workspace_readonly with lease_token) are permitted (one call at a time, never in parallel)."
    out_payload: dict[str, Any] = {"ok": True, "action": "get_session_tree_with_stats" if include_stats else "get_session_tree", "assistant_guidance": build_mode_guidance("status_checkin", tree_msg + follow_msg), **stats_extra, **tree_bundle}
    if is_disc: out_payload["discovery_mode"], out_payload["mounted"] = True, False
    elif not include_stats and lease_pid: attach_checkin_advice(out_payload, lease_pid)
    return _compact_session_tree_payload(scrub_nxl_tokens(out_payload), max_bytes=17500)


_OPS_CORE = ("ok", "locked", "status", "action", "job_id", "conversation_id", "error")


def _trim_wire_str(cur: str) -> str:
    nxt = max(0, min(len(cur) - 1, int(len(cur) * 0.6)))
    return cur[:nxt] if nxt <= 14 else cur[: nxt - 14] + "...[compacted]"


def _shrink_ops_overflow(clean: dict[str, Any]) -> str:
    """Hard safety net keeping oversized manage_background_run dicts <19.5 KB raw & escaped."""
    clean["wire_compacted"], core = True, set(_OPS_CORE) | {"wire_compacted"}
    for _ in range(64):
        if within_wire_budget((out := _compact_json(clean)), 18500, 19499): return out
        if not (non_core := [k for k in clean if k not in core]): break
        bk = max(non_core, key=lambda k: len(_compact_json(clean[k])))
        val = clean[bk]
        if isinstance(val, list) and len(val) > 1: clean[bk] = val[: max(1, len(val) // 2)]
        elif isinstance(val, str) and len(val) > 200: clean[bk] = val[: max(80, len(val) // 2)] + "...[compacted]"
        else: clean.pop(bk, None)
    mini = {k: (clean[k] if (clean[k] is None or isinstance(clean[k], (bool, int, float, str))) else _compact_json(clean[k])) for k in _OPS_CORE if k in clean}
    mini["wire_compacted"] = True
    while not within_wire_budget((out := _compact_json(mini)), 18500, 19499):
        if not (skeys := [k for k, v in mini.items() if isinstance(v, str) and v]): break
        lk = max(skeys, key=lambda k: len(json.dumps(mini[k], ensure_ascii=False).encode("utf-8")))
        mini[lk] = _trim_wire_str(mini[lk])
    return out


def _enforce_ops_wire_cap(res: str | dict[str, Any]) -> str:
    """Scrub nxl_ tokens and enforce <19.5 KB raw & JSON-escaped wire cap on manage_background_run."""
    if isinstance(res, str):
        try: obj = json.loads(res)
        except (ValueError, TypeError): obj = None
        if isinstance(obj, dict):
            if (clean := scrub_nxl_tokens(obj)) == obj and within_wire_budget(res, 18500, 19499): return res
            res = clean
        else:
            txt = scrub_nxl_tokens(res)
            if isinstance(obj, list):
                co = scrub_nxl_tokens(obj)
                while not within_wire_budget((txt := _compact_json(co)), 18500, 19499) and co: co = co[: len(co) // 2]
            while not within_wire_budget(txt, 18500, 19499) and txt: txt = _trim_wire_str(txt)
            return txt
    clean = scrub_nxl_tokens(res) if isinstance(res, dict) else {"ok": False, "error": scrub_nxl_tokens(str(res))}
    out = compact_payload_to_wire_budget(clean, serializer=_compact_json, max_raw_bytes=18500, max_escaped_bytes=19499)
    return out if within_wire_budget(out, 18500, 19499) else _shrink_ops_overflow(clean)


def _dispatch_models_action(style_clean: str) -> str:
    from agy_nexus.catalog_report import build_unmapped_issue_url, finalize_unmapped_models
    from agy_nexus.catalog_sync import get_catalog_sync_status
    from agy_nexus.cost_ledger import read_model_drift_status
    from agy_nexus.model_pricing import load_model_catalog
    if style_clean == "ascii": return _build_models_ascii_response(action="models")
    drift = read_model_drift_status(_eff_bg())
    unmapped = finalize_unmapped_models({}, drift_status=drift)
    quota_status = get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=_eff_bg())
    payload: dict[str, Any] = {
        "ok": True, "action": "models", "style": style_clean,
        "assistant_guidance": build_mode_guidance("status_checkin", "Structured 8-model pricing catalog and latest drift check retrieved. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."),
        "quota_and_pools": quota_status, "model_drift_status": drift,
        "catalog_sync": get_catalog_sync_status(data_dir=AGY_DATA_DIR, bg_dir=_eff_bg(), allow_network=False),
        "unmapped_models": unmapped, "unmapped_issue_url": build_unmapped_issue_url(unmapped), "models": load_model_catalog().get("models") or [],
    }
    if alerts := _collect_calibrator_alerts(quota_status): payload["calibrator_alerts"] = alerts
    return _enforce_ops_wire_cap(payload)


_BG_DISCOVERY_KEYS = ("job_id", "ok", "status", "task_kind", "model_key", "project_id", "project_name", "created_at", "finished_at", "cost_usd", "error")
_BG_MOUNTED_KEYS = ("job_id", "ok", "status", "task_kind", "model_key", "workspace_path", "applied_files", "patch_bytes", "summary", "cost_usd", "created_at", "finished_at", "error")


def _compact_bg_job(job: dict[str, Any], *, discovery: bool) -> dict[str, Any]:
    keys = _BG_DISCOVERY_KEYS if discovery else _BG_MOUNTED_KEYS
    return {k: job[k] for k in keys if k in job and job[k] not in ("", None)}


def _scoped_bg_api_jobs(
    bg_dir: Path, lease: dict[str, Any], *, limit: int = 10, job_id: str = "", compact: bool = False,
) -> list[dict[str, Any]]:
    """Return lease-scoped `bg-api-*.json` jobs (optionally compacted or filtered by `job_id`)."""
    lease_pid, is_disc = str(lease.get("project_id") or "").strip(), is_discovery_lease(lease)
    if not lease_pid and not is_disc: return []
    jobs = collect_background_api_jobs(bg_dir, limit=max(limit, 25) if job_id else limit)
    if is_disc:
        scoped = jobs
    else:
        _, conv_ws, _ = resolve_conv_project_and_workspace(str(lease.get("session_id") or ""), "")
        scoped = filter_tickets_to_project(jobs, lease_pid, bound_ws_paths=(conv_ws,) if conv_ws else ())
    clean_jid = re.sub(r"[^A-Za-z0-9_-]", "", job_id.strip()).removeprefix("bg-api-") if job_id else ""
    if clean_jid and clean_jid.lower() != "latest":
        scoped = [j for j in scoped if str(j.get("job_id") or "") == clean_jid]
    return [_compact_bg_job(j, discovery=is_disc) for j in scoped[:limit]] if (is_disc or compact) else scoped[:limit]


def _handle_api_run_action(
    *, lease: dict[str, Any], bg_dir: Path, task_kind: str, model: str, prompt: str, notes: str,
    workspace_path: str, target_files: list[str] | str, run_async: bool, style_clean: str,
) -> str:
    """Authorize read_handoff lease + workspace scope and dispatch bounded Background API Run."""
    if not scope_satisfies(str(lease.get("scope") or "read_only"), "read_handoff", standing=bool(lease.get("standing"))):
        return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_DENIED", "Action 'api_run' requires a 'read_handoff' scope lease."))
    lease_pid, lease_pname = str(lease.get("project_id") or "").strip(), str(lease.get("project_name") or "").strip()
    _, conv_ws, _ = resolve_conv_project_and_workspace(str(lease.get("session_id") or ""), "")
    eff_ws = workspace_path.strip() or conv_ws or ((_load_projects_map().get(lease_pid, {}).get("workspace_paths") or [""])[0])
    if workspace_path.strip() and lease_pid:
        ws_ok = bool(filter_tickets_to_project([{"workspace_path": eff_ws}], lease_pid, bound_ws_paths=(conv_ws,) if conv_ws else ()) or canonical_project_matches(eff_ws, lease_pid, lease_pname))
        if not ws_ok: return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_MISMATCH", f"Workspace {eff_ws!r} is outside this chat's scoped lease."))
    res = dispatch_background_api_run({"task_kind": task_kind or "verify", "model": model or "hydrogen", "prompt": (prompt or notes).strip(), "workspace_path": eff_ws, "target_files": target_files, "async": bool(run_async) and style_clean != "sync", "project_id": lease_pid}, bg_dir=bg_dir)
    return _enforce_ops_wire_cap({"action": "api_run", "assistant_guidance": build_mode_guidance("status_checkin", "STOP AND REPLY TO USER NOW."), **res})


def _resolve_bg_api_status(raw_jid: str, bg_dir: Path, lease: dict[str, Any]) -> str | None:
    """Resolve status for `bg-api-*` or unprefixed Background API run IDs without misrouting legacy jobs."""
    safe_raw = re.sub(r"[^A-Za-z0-9_-]", "", raw_jid)
    clean_jid = safe_raw.removeprefix("bg-api-")
    if not raw_jid or not clean_jid or raw_jid.lower() == "latest": return None
    api_file = bg_dir / f"bg-api-{clean_jid}.json"
    if not (api_file.is_file() or api_file.is_symlink() or raw_jid.startswith("bg-api-")):
        allowed_sids = {str(lease.get("session_id") or "").strip(), *(str(s).strip() for s in (lease.get("session_ids") or []) if str(s).strip())} - {""}
        is_legacy = raw_jid.startswith(("job-", "job_")) or bool(safe_raw and (bg_dir / f"{safe_raw}.json").is_file())
        is_uuid = bool(re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", raw_jid))
        if is_legacy or is_uuid or safe_raw in allowed_sids or resolve_session_identifier_readonly(raw_jid, bg_dir=bg_dir) or not re.fullmatch(r"[A-Za-z0-9_-]{4,32}", clean_jid):
            return None
    raw_obj: Any = None
    if api_file.is_file() and not api_file.is_symlink():
        try: raw_obj = json.loads(api_file.read_text(encoding="utf-8"))
        except (OSError, ValueError): raw_obj = None
    if not isinstance(raw_obj, dict):
        return _enforce_ops_wire_cap(json.dumps({"ok": False, "status": "NOT_FOUND", "job_id": clean_jid, "error": f"Background API job {clean_jid!r} not found."}, indent=2))
    scrubbed = scrub_nxl_tokens(raw_obj)
    if is_discovery_lease(lease): matched = [_compact_bg_job(scrubbed, discovery=True)]
    else:
        _, conv_ws, _ = resolve_conv_project_and_workspace(str(lease.get("session_id") or ""), "")
        matched = filter_tickets_to_project([scrubbed], str(lease.get("project_id") or "").strip(), bound_ws_paths=(conv_ws,) if conv_ws else ())
        if not matched: return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_MISMATCH", f"Job {raw_jid!r} is outside this chat's scoped lease."))
    return _enforce_ops_wire_cap({"ok": True, "action": "status", "job_id": clean_jid, "job_metadata": matched[0], "background_api_jobs": matched, "assistant_guidance": build_mode_guidance("status_checkin", "Background API job status retrieved. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel).")})


def _handle_job_status_or_tail(
    action_clean: str, job_id: str, tail_lines: int, period: str, *, lease: dict[str, Any], lease_pid: str = "",
) -> str:
    if action_clean == "stop" and not scope_satisfies(str(lease.get("scope") or "read_only"), "read_handoff", standing=bool(lease.get("standing"))):
        return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_DENIED", f"Action '{action_clean}' requires a 'read_handoff' scope lease."))
    if action_clean not in ("", "status", "job_status", "check", "tail", "stop", "list"):
        return _enforce_ops_wire_cap(json.dumps({"ok": False, "status": "UNSUPPORTED_ACTION", "error": f"Unsupported action '{action_clean}'."}, indent=2))
    bg_dir, is_disc = _eff_bg(), is_discovery_lease(lease)
    if is_disc and action_clean == "tail":
        return _enforce_ops_wire_cap(lease_error_payload("LEASE_NOT_MOUNTED", "Unpinned discovery/monitor lease cannot tail raw logs or job transcripts; request a project-pinned lease."))
    if action_clean == "list":
        return _enforce_ops_wire_cap({"ok": True, "action": "list", "background_api_jobs": _scoped_bg_api_jobs(bg_dir, lease, limit=max(5, min(tail_lines, 50)), job_id=job_id, compact=True), "assistant_guidance": build_mode_guidance("status_checkin", "Background API jobs retrieved. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel).")})
    raw_jid = job_id.strip()
    safe_jid = re.sub(r"[^A-Za-z0-9_-]", "", raw_jid).removeprefix("bg-api-") if raw_jid else ""
    is_bg_api_id = bool(raw_jid and (raw_jid.lower().startswith("bg-api-") or (safe_jid and (bg_dir / f"bg-api-{safe_jid}.json").is_file())))
    if action_clean in ("", "status", "job_status", "check") and raw_jid and (not is_disc or is_bg_api_id):
        if (api_resp := _resolve_bg_api_status(raw_jid, bg_dir, lease)) is not None: return _enforce_ops_wire_cap(api_resp)
    if is_disc:
        proj_flt = "" if (not raw_jid or raw_jid.lower() == "latest" or raw_jid.lower().startswith(("bg-api-", "job-", "job_"))) else raw_jid
        tree_sum = _scrub_unmounted_tree(build_project_session_tree(active_only=False, project_filter=proj_flt, limit=max(5, min(tail_lines, 25)), bg_dir=bg_dir, include_details=False))
        qp = _compact_quota_for_mcp(get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=bg_dir))
        out_d: dict[str, Any] = {
            "ok": True, "action": "status", "discovery_mode": True, "mounted": False,
            "assistant_guidance": build_mode_guidance("status_checkin", "Cross-project operational status retrieved (metadata only; brain files and log tails omitted while unmounted)."),
            "quota_and_pools": qp, "background_api_jobs": _scoped_bg_api_jobs(bg_dir, lease, limit=10, compact=True),
            **{k: tree_sum[k] for k in ("projects_count", "sessions_count", "staged_handoffs_count", "in_work_handoffs_count", "completed_handoffs_count", "projects", "ascii_tree") if k in tree_sum},
        }
        return _enforce_ops_wire_cap(_compact_session_tree_payload(scrub_nxl_tokens(out_d), max_bytes=17500))
    err_json, conv_id, job_file, job_data, safe_job_id = resolve_job_for_lease(raw_jid, lease, bg_dir)
    if err_json is not None: return _enforce_ops_wire_cap(err_json)
    if not conv_id: return _enforce_ops_wire_cap(json.dumps({"ok": False, "error": "No leased session and no valid job_id provided."}, indent=2))
    db_info: dict[str, Any] = {}
    if AGY_DB_FILE.is_file():
        try:
            with sqlite3.connect(f"file:{AGY_DB_FILE}?mode=ro", uri=True) as con:
                row = con.execute("SELECT title, status, step_count, last_modified_time, not_fully_idle, killed FROM conversation_summaries WHERE conversation_id = ?", (conv_id,)).fetchone()
            if row: db_info = {"title": row[0], "status": row[1], "step_count": row[2], "last_modified": row[3], "not_fully_idle": bool(row[4]), "killed": bool(row[5])}
        except Exception: pass
    transcript_file = AGY_BRAIN_DIR / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    raw_lines: list[str] = []
    if transcript_file.is_file():
        try: raw_lines = [l for l in transcript_file.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()][-max(1, min(tail_lines, 60)):]
        except Exception: pass
    parsed_tail, pending_app = [_summarize_jsonl_line(l) for l in raw_lines], extract_pending_approval(transcript_file)
    if action_clean == "tail":
        return _enforce_ops_wire_cap({"ok": True, "conversation_id": conv_id, "job_id": safe_job_id, "assistant_guidance": build_mode_guidance("status_checkin", "Transcript tail retrieved. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."), "pending_approval": pending_app, "tail_lines_count": len(parsed_tail), "transcript_tail": parsed_tail})
    if action_clean == "stop":
        if job_file and job_file.is_file():
            job_data["stopped_at"] = datetime.now(timezone.utc).isoformat()
            job_file.write_text(json.dumps(job_data, indent=2) + "\n", encoding="utf-8")
        return _enforce_ops_wire_cap(json.dumps({"ok": True, "action": "stop", "conversation_id": conv_id, "job_id": safe_job_id, "assistant_guidance": build_mode_guidance("status_checkin", "STOP AND REPLY TO USER NOW."), "message": "Job status marked as stopped."}, indent=2))
    eff_pid = lease_pid or str(lease.get("project_id") or "")
    stats_fallback = build_nexus_stats_bundle(data_dir=AGY_DATA_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, config_dir=AGY_CONFIG_DIR, bg_dir=bg_dir, period=period or "last_90d", project_id=eff_pid)
    return _enforce_ops_wire_cap({
        "ok": True, "action": "status", "conversation_id": conv_id, "job_id": safe_job_id,
        "assistant_guidance": build_mode_guidance("status_checkin", "Job and session status retrieved. If stats were requested, display ascii_mobile_report inside a ```text block; otherwise report job/session status. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."),
        "ascii_mobile_report": stats_fallback.get("ascii_mobile_report", ""), "quota_and_pools": _compact_quota_for_mcp(stats_fallback.get("quota_and_pools", {})),
        "job_metadata": job_data, "db_info": db_info, "pending_approval": pending_app, "has_gui_lock": (AGY_PRESENCE_DIR / f"{conv_id}.lock").is_file(),
        "recent_events_count": len(parsed_tail), "recent_sample": parsed_tail[-4:] if parsed_tail else [], "background_api_jobs": _scoped_bg_api_jobs(bg_dir, lease, limit=10, compact=True),
    })


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def manage_background_run(
    action: str = "status", job_id: str = "", tail_lines: int = 40, period: str = "last_90d",
    style: str = "default", client_product: str = "", client_tokens_reported: int = 0,
    task_kind: str = "", model: str = "hydrogen", prompt: str = "", notes: str = "",
    workspace_path: str = "", target_files: list[str] | str = "", run_async: bool = True,
    lease_token: str = "", spoken_passphrase: str = "",
) -> str:
    """Read stats, models, jobs, or API run."""
    action_clean, style_clean = action.strip().lower(), (style or "default").strip().lower()
    is_mut = action_clean in ("api_run", "background_api_run", "stop", "export_notebook", "notebook", "sync_notebook")
    ok, err_json, lease = require_mcp_lease(
        lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_eff_bg(),
        required_scope=("read_handoff" if is_mut else ""), allow_standing_fallback=(not is_mut),
        allow_discovery=(not is_mut), touch=True,
    )
    if not ok or not lease: return _enforce_ops_wire_cap(err_json or lease_required_json())
    bg_dir, lease_pid = _eff_bg(), str(lease.get("project_id") or "")
    if action_clean in ("api_run", "background_api_run"):
        return _enforce_ops_wire_cap(_handle_api_run_action(lease=lease, bg_dir=bg_dir, task_kind=task_kind, model=model, prompt=prompt, notes=notes, workspace_path=workspace_path, target_files=target_files, run_async=run_async, style_clean=style_clean))
    if action_clean in ("models", "model_status", "models_status"): return _enforce_ops_wire_cap(_dispatch_models_action(style_clean))
    if action_clean in ("sessions", "session_status", "session_tree", "tree"):
        lease_pname, raw_jid, is_disc = str(lease.get("project_name") or ""), job_id.strip(), is_discovery_lease(lease)
        if not is_disc and raw_jid and raw_jid.lower() != "latest" and not canonical_project_matches(raw_jid, lease_pid, lease_pname):
            return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_MISMATCH", f"Project filter {raw_jid!r} does not match leased project {lease_pname or lease_pid!r}."))
        proj_flt = (raw_jid if raw_jid and raw_jid.lower() != "latest" else "") if is_disc else lease_pid
        raw_tree = build_project_session_tree(active_only=(style_clean == "active"), project_filter=proj_flt, limit=max(5, min(tail_lines, 40)), bg_dir=bg_dir, include_details=(not is_disc))
        tree_bundle = _scrub_unmounted_tree(raw_tree) if is_disc else scope_tree_bundle(raw_tree, lease_pid)
        out_t: dict[str, Any] = {"ok": True, "action": action_clean, "assistant_guidance": build_mode_guidance("status_checkin", "Display ascii_tree inside a fenced ```text block; refer to sessions by project name + short #ticket in prose (keep 36-char UUIDs strictly inside hidden query attrs). Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."), **tree_bundle}
        if is_disc: out_t["discovery_mode"], out_t["mounted"] = True, False
        return _enforce_ops_wire_cap(out_t)
    if action_clean in ("export_notebook", "notebook", "sync_notebook"):
        if not scope_satisfies(str(lease.get("scope") or "read_only"), "read_handoff", standing=bool(lease.get("standing"))):
            return _enforce_ops_wire_cap(lease_error_payload("LEASE_SCOPE_DENIED", f"Action '{action_clean}' requires a 'read_handoff' scope lease."))
        export_res = export_notebook_bundle(brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, bg_dir=bg_dir, projects_map=_load_projects_map(), project_id=lease_pid)
        return _enforce_ops_wire_cap({"ok": True, "action": "export_notebook", "assistant_guidance": build_mode_guidance("status_checkin", "Session walkthrough.md and implementation_plan.md artifacts exported with SHA-256 deduplication. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."), **export_res})
    if action_clean in ("stats", "dashboard", "quota", "heatmap"):
        bundle = build_nexus_stats_bundle(data_dir=AGY_DATA_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, config_dir=AGY_CONFIG_DIR, bg_dir=bg_dir, period=period, style=style, project_id=lease_pid)
        drop_keys = {"heatmap_series", "velocity_series", "model_series", "workspace_series", "subagent_series", "project_hierarchy", "project_sessions_series", "project_scope", "ascii_mobile_dashboard", "ascii_report_default", "ascii_report_quick", "ascii_report_rich", "summary", "project_session_tree", "hourly_whiskers", "hourly_horizons", "all_workspaces", "top_workspaces", "subagent_role_breakdown", "subagent_list", "wire_telemetry", "code_health", "routing_telemetry", "backup_321", "gemini_api_budget", "run_advisor", "pool_split_recent", "pool_split", "daily_cost_by_pool", "error_summary", "rework_summary", "home_billing", "project_billing", "model_rate_card", "speed_first_pass", "difficulty_workload", "doorway_cidr_radar"}
        compact_bundle = {k: v for k, v in bundle.items() if k not in drop_keys}
        if "quota_and_pools" in compact_bundle: compact_bundle["quota_and_pools"] = _compact_quota_for_mcp(compact_bundle["quota_and_pools"])
        if isinstance(compact_bundle.get("usage_calibrator"), dict): compact_bundle["usage_calibrator"] = _compact_usage_calibrator(compact_bundle["usage_calibrator"])
        if isinstance(compact_bundle.get("billing_comparison"), dict): compact_bundle["billing_comparison"] = {k: v for k, v in compact_bundle["billing_comparison"].items() if k != "tiers"}
        if isinstance(compact_bundle.get("model_usage_vs_target"), list):
            mvt_keys = ("model_key", "label", "actual_calls", "est_tokens", "est_cost_usd", "actual_pct", "target_pct", "status")
            compact_bundle["model_usage_vs_target"] = [{k: r[k] for k in mvt_keys if k in r} for r in compact_bundle["model_usage_vs_target"] if isinstance(r, dict)]
        compact_bundle["background_api_jobs"] = _scoped_bg_api_jobs(bg_dir, lease, limit=10, compact=True)
        return _enforce_ops_wire_cap({"ok": True, "action": "stats", "assistant_guidance": build_mode_guidance("status_checkin", "Display ascii_mobile_report inside a fenced ```text code block first followed by a concise 3-bullet summary of Google 20x Pool share, Dual-Pool Quota & Resets, and Top Projects. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."), **compact_bundle})
    if action_clean in ("telemetry", "wire", "logs"):
        return _enforce_ops_wire_cap({"ok": True, "action": "telemetry", "assistant_guidance": build_mode_guidance("status_checkin", "Wire telemetry and quota summary retrieved. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."), "wire_telemetry": get_wire_telemetry_summary(bg_dir, limit=25), "quota_and_pools": get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=bg_dir)})
    return _enforce_ops_wire_cap(_handle_job_status_or_tail(action_clean, job_id, tail_lines, period, lease=lease, lease_pid=lease_pid))


def _build_models_ascii_response(action: str = "") -> str:
    """Build public <=76-col 8-model, subagent, pricing & drift report payload (zero private secrets)."""
    from agy_nexus.ascii_models import render_ascii_models_status
    bg_dir = _eff_bg()
    quota_status = get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=bg_dir)
    payload: dict[str, Any] = {
        "ok": True, "style": "ascii",
        "assistant_guidance": build_mode_guidance("status_checkin", "Display ascii_models_report verbatim inside a fenced ```text code block. Sequential read-only follow-up calls are permitted (one call at a time, never in parallel)."),
        "ascii_models_report": render_ascii_models_status(data_dir=AGY_DATA_DIR, agy_config_dir=AGY_CONFIG_DIR, bg_dir=bg_dir),
        **({"action": action} if action else {"status": "OK", "active_profile": quota_status.get("active_tier_profile", quota_status.get("active_profile", "ultra-20x"))}),
    }
    if alerts := _collect_calibrator_alerts(quota_status, compact=True): payload["calibrator_alerts"] = alerts
    return _enforce_ops_wire_cap(payload)


def _inspect_customization_item(inspect_name: str, ws_path: Path | None) -> dict[str, Any]:
    """Resolve and line-slice a single requested skill, agent, or rule file."""
    clean_q, in_s, in_e, in_c = parse_inline_line_spec(inspect_name.strip())
    q_cand = (clean_q or inspect_name.strip()).strip()
    safe_q = q_cand if re.fullmatch(r"(?:(?:skill|skills|agent|agents|rule|rules|global|workspace):)?[A-Za-z0-9_.-]{1,80}", q_cand) and ".." not in q_cand else ""
    resolved_f = resolve_customization_file(safe_q, AGY_CONFIG_DIR, AGY_DATA_DIR, ws_path) if safe_q else None
    if resolved_f and resolved_f.is_file():
        slice_meta = slice_file_content(full_text=resolved_f.read_text(encoding="utf-8", errors="replace"), clean_path=resolved_f.name, per_file_cap=min(MAX_FILE_CHARS, 7500), inline_start_line=in_s, inline_end_line=in_e, center_line=in_c)
        return {"requested": inspect_name.strip(), "path": str(resolved_f), **slice_meta}
    return {"requested": inspect_name.strip(), "error": f"Could not resolve skill, agent, or rule '{inspect_name}'."}


def _discover_host_bridge_summary() -> dict[str, Any]:
    """Query Host Companion discover endpoint briefly for live Language Server metadata."""
    try:
        req = urllib.request.Request(cfg.AGY_HOST_BRIDGE_URL, data=json.dumps({"action": "discover"}).encode("utf-8"), headers=cfg.get_host_bridge_headers(), method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            ls_discovery = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as e:
        ls_discovery = {"ok": False, "error": str(e)}
    out: dict[str, Any] = {
        "ok": bool(ls_discovery.get("ok")), "ls_reachable": bool(ls_discovery.get("ok") and ls_discovery.get("ls_address")),
        "ls_address": ls_discovery.get("ls_address", ""), "projects_count": len(ls_discovery.get("projects") or []),
    }
    if ls_discovery.get("error"): out["error"] = ls_discovery["error"]
    return out


def _collect_runtime_model_audit(quota_status: dict[str, Any] | None = None) -> dict[str, Any]:
    from agy_nexus.catalog_sync import get_catalog_sync_status
    from agy_nexus.stats import build_nexus_stats_bundle
    bg_dir = _eff_bg()
    sync = get_catalog_sync_status(data_dir=AGY_DATA_DIR, bg_dir=bg_dir, allow_network=False)
    compact_sync = {k: sync.get(k) for k in ("status", "upstream_branch", "checked_at", "bundled_revision", "effective_revision", "upstream_revision", "override_active", "update_available", "local_repo_dirty")}
    sub_adj, unmapped, unmapped_url, mvt = [], [], "", None
    try:
        b = build_nexus_stats_bundle(brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, agy_config_dir=AGY_CONFIG_DIR, bg_dir=bg_dir, data_dir=AGY_DATA_DIR, period="last_30d", include_ascii=False, compact_sessions=True)
        sub_adj = [{"role": r.get("role"), "runs": r.get("runs"), "intended": r.get("intended_model_label"), "actual": r.get("actual_model_label"), "actual_pct": r.get("actual_dominant_pct"), "inherited": r.get("is_inherited"), "diverged": r.get("model_diverged"), "status": r.get("adjudication_status"), "text": r.get("adjudication_text")} for r in (b.get("subagent_list") or [])[:20]]
        unmapped, unmapped_url, mvt = (b.get("unmapped_models") or []), str(b.get("unmapped_issue_url") or ""), b.get("model_usage_vs_target")
    except Exception: pass
    out: dict[str, Any] = {"subagent_adjudication": sub_adj, "unmapped_models": unmapped, "unmapped_issue_url": unmapped_url, "catalog_sync": compact_sync}
    if quota_status is not None and (alerts := _collect_calibrator_alerts(quota_status, mvt)): out["calibrator_alerts"] = alerts
    return out


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def list_models_and_agents(
    include_skills: bool = True, include_rules: bool = True, skill_scope_filter: str = "core",
    inspect_name: str = "", style: str = "json", lease_token: str = "", spoken_passphrase: str = "",
) -> str:
    """Agents, skills, rules & quota."""
    style_clean = (style or "json").strip().lower()
    if style_clean == "ascii" and not include_skills and not include_rules and not (inspect_name or "").strip():
        return _build_models_ascii_response()
    ok, err_json, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_eff_bg(), touch=True)
    if not ok or not lease: return err_json or lease_required_json()
    lease_pid, lease_sid = str(lease.get("project_id") or ""), str(lease.get("session_id") or "")
    _, conv_ws, _ = resolve_conv_project_and_workspace(lease_sid, "")
    ws_str = conv_ws or ((_load_projects_map().get(lease_pid, {}).get("workspace_paths") or [""])[0])
    ws_path = Path(ws_str).resolve() if ws_str and Path(ws_str).is_dir() else None
    agents_list = collect_agents_inventory(AGY_CONFIG_DIR, ws_path)
    skills_list = collect_skills_inventory(AGY_CONFIG_DIR, AGY_DATA_DIR, ws_path, scope_filter=skill_scope_filter) if include_skills else []
    plugin_bundles = collect_plugin_bundles_summary(AGY_CONFIG_DIR) if include_skills else []
    rules_inv = collect_rules_inventory(AGY_CONFIG_DIR, ws_path) if include_rules else {}
    session_scope = evaluate_session_customization_scope(ws_str, AGY_CONFIG_DIR, AGY_GITLAB_DIR)
    quota_status = get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=_eff_bg())
    inspected_item = _inspect_customization_item(inspect_name, ws_path) if inspect_name.strip() else {}
    active_profile = quota_status.get("active_tier_profile", quota_status.get("active_profile", "ultra-20x"))
    runtime_audit = _collect_runtime_model_audit(quota_status)
    out_payload: dict[str, Any] = {
        "ok": True, "status": "OK",
        "assistant_guidance": build_mode_guidance("status_checkin", "Agents, skills, rules, and model quota inventory retrieved. Synthesize directly or issue a sequential read-only follow-up call (e.g. inspect_name or ask_workspace_readonly with lease_token, one call at a time, up to 4 sequential hops/turn—never in parallel)."),
        "active_profile": active_profile, "quota_and_pools": quota_status,
        "customization_scope_policy": CUSTOMIZATION_SCOPE_POLICY, "session_customization_scope": session_scope,
        "agents_count": len(agents_list), "agents": agents_list, "skills_count": len(skills_list), "skills": skills_list,
        "plugin_skill_bundles": plugin_bundles, "rules_inventory": rules_inv,
        "configured_mcp_servers": _get_configured_mcp_servers(), "project_hygiene_standards": MODULAR_HYGIENE_STANDARDS,
        "context_window_config": {"ttl_seconds": TTL_SECONDS, "max_file_chars": MAX_FILE_CHARS, "max_total_file_chars": MAX_TOTAL_FILE_CHARS, "max_files_per_call": MAX_FILES_PER_CALL, "max_diff_chars": MAX_DIFF_CHARS, "max_transcript_turns": MAX_TRANSCRIPT_TURNS},
        "language_server": _discover_host_bridge_summary(), **runtime_audit,
    }
    if inspected_item: out_payload["inspected_item"] = inspected_item
    out_payload = scrub_nxl_tokens(out_payload)
    out_json = _compact_json(out_payload)
    if not within_wire_budget(out_json) and inspected_item and isinstance(inspected_item.get("content"), str):
        content_s = inspected_item["content"]
        excess = len(out_json.encode("utf-8")) - 17500
        inspected_item["content"] = content_s[: max(900, len(content_s) - max(excess, 1500))] + "\n... [compacted for <20KB wire ceiling — use ask_workspace_readonly with start_line/end_line]"
        inspected_item["truncated"] = True
        out_json = _compact_json(out_payload)
    if not within_wire_budget(out_json) and isinstance(out_payload.get("skills"), list):
        for sk in out_payload["skills"]:
            if isinstance(sk, dict) and "description" in sk: sk["description"] = str(sk["description"])[:60]
    return compact_payload_to_wire_budget(out_payload, serializer=_compact_json)
