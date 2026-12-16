#!/usr/bin/env python3
"""agy_nexus.project_stats — Project-Scoped Stats Filtering, Session Roster & Code Health."""
from __future__ import annotations

import inspect, re, threading, time
from pathlib import Path
from typing import Any

from agy_nexus.git_remote import count_project_captures_fast, read_project_git_remote, read_relay_cockpit_signals
from agy_nexus.git_topology import summarize_project_git_cached
from agy_nexus.hygiene import is_sensitive_filename, resolve_source_repo_root
from agy_nexus.media_discovery import clean_truncated_backticks, format_relative_age, parse_iso_epoch
from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.stats_series import _sum_slots, _sum_slots_usd, resolve_canonical_project, resolve_root_conversation
from agy_nexus.telemetry_scanner import normalize_workspace_name, to_1h_slot

ROLLOVER_SEAM_STEPS = 700
CODE_EXTS = frozenset({".py", ".js", ".ts", ".tsx", ".jsx", ".css", ".html", ".go", ".rs", ".vue", ".sh", ".sql"})
SKIP_CODE_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "vendor", ".next", ".cache", "target"})

_PROJECT_HEALTH_CACHE_TTL = 300.0
_PROJECT_HEALTH_CACHE_LOCK = threading.Lock()
_PROJECT_HEALTH_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_PROJECT_HEALTH_CACHE_GEN = 0
_PROJECT_HEALTH_REFRESHING: set[str] = set()


def clear_project_code_health_cache() -> None:
    """Clear the in-memory per-workspace code health cache."""
    global _PROJECT_HEALTH_CACHE_GEN
    with _PROJECT_HEALTH_CACHE_LOCK: _PROJECT_HEALTH_CACHE.clear(); _PROJECT_HEALTH_CACHE_GEN += 1


def _project_signal_keys(pid: str, pslug: str, pname: str, eff_ws: list[str]) -> tuple[str, ...]:
    ws_slug = Path(eff_ws[0]).name.lower() if eff_ws else ""
    p_norm = re.sub(r"[^a-z0-9]+", "-", pname.lower()).strip("-")
    return tuple(k for k in (pid, pid.lower(), pslug.lower(), pid.removeprefix("ws:").lower(), ws_slug, p_norm) if k)


def _pick_working_on_now(entry: dict[str, Any], working_map: dict[str, str], pid: str, pslug: str, pname: str, eff_ws: list[str]) -> str:
    """Resolve working_on_now from relay status board or latest non-retired session."""
    for key in _project_signal_keys(pid, pslug, pname, eff_ws):
        if val := str(working_map.get(key) or "").strip(): return clean_truncated_backticks(val, 240)
    sessions = [s for s in (entry.get("sessions") or ()) if isinstance(s, dict) and not s.get("is_retired") and str(s.get("status") or "").upper() != "RETIRED"]
    if not sessions: return ""
    top = max(sessions, key=lambda s: (bool(s.get("is_running")), float(s.get("last_updated_ts") or 0.0), int(s.get("step_count") or 0)))
    title, preview = str(top.get("title") or "").strip(), str(top.get("task_preview") or "").strip()
    if preview.lower() == "no active task checklist": preview = ""
    if title and title.lower() != "untitled conversation" and not (preview and title == str(top.get("conversation_id") or "")[:8]): return clean_truncated_backticks(title, 240)
    return clean_truncated_backticks(preview or title, 240)


def enrich_cockpit_project_entry(
    entry: dict[str, Any], *, ws_paths: list[str] | None = None, bg_dir: Path | None = None,
    brain_dir: Path | None = None, relay_signals: dict[str, Any] | None = None, demo_mode: bool = False,
) -> dict[str, Any]:
    """Attach cockpit metadata (handoff totals, relay signals, capture count, working_on_now, git remote)."""
    pid, pname = str(entry.get("project_id") or ""), str(entry.get("project_name") or entry.get("project_id") or "")
    eff_ws = [str(w) for w in (ws_paths if ws_paths is not None else (entry.get("workspaces") or ())) if w]
    if (wp := str(entry.get("workspace_path") or "").strip()) and wp not in eff_ws: eff_ws.append(wp)
    raw_slug = str(entry.get("slug") or "").strip() or ((Path(eff_ws[0]).parent.name if "/worktrees/" in eff_ws[0] else Path(eff_ws[0]).name) if eff_ws else re.sub(r"[^a-z0-9_-]+", "-", pid.lower()).strip("-"))
    pslug = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_slug).strip("-")[:64] if raw_slug else ""
    signals = relay_signals if relay_signals is not None else read_relay_cockpit_signals(bg_dir=bg_dir)
    unread_map, working_map = signals.get("unread_by_project") or {}, signals.get("working_by_project") or {}
    sess_objs = [s for s in (entry.get("sessions") or ()) if isinstance(s, dict)]
    cids = [str(s.get("conversation_id") or "") for s in sess_objs if not (s.get("is_retired") or str(s.get("status") or "").upper() == "RETIRED")] if sess_objs else [str(x) for x in (entry.get("session_ids") or ()) if x]
    remote = read_project_git_remote(eff_ws, project_slug=pslug, project_name=pname, demo_mode=demo_mode)
    unread_val = next((unread_map[k] for k in _project_signal_keys(pid, pslug, pname, eff_ws) if k in unread_map), 0)
    cap_kw: dict[str, Any] = {"brain_dir": brain_dir, **({"project_slug": pslug} if "project_slug" in inspect.signature(count_project_captures_fast).parameters else {})}
    active_git_sess = sum(1 for s in sess_objs if bool(s.get("is_running")) or bool(s.get("is_pinned")))
    entry.update({
        "slug": pslug, "active_staged_handoffs": int(entry.get("staged_count") or 0) + int(entry.get("in_work_handoff_count") or 0),
        "unread_relays": int(unread_val or 0), "capture_count": count_project_captures_fast(cids, **cap_kw),
        "working_on_now": _pick_working_on_now(entry, working_map, pid, pslug, pname, eff_ws),
        "git_summary": summarize_project_git_cached(eff_ws, project_slug=pslug, project_id=pid, active_sessions_count=active_git_sess), **remote,
    })
    return entry


def resolve_session_project_identity(
    cid: str, db_convs: dict[str, dict[str, Any]], live_sess_map: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
) -> tuple[str, str, str, str]:
    """Return (root_cid, project_id, project_name, workspace_path) for any conversation or subagent."""
    meta = db_convs.get(cid, {})
    is_sub = bool(meta.get("is_subagent"))
    root_cid = resolve_root_conversation(cid, db_convs) if is_sub else cid
    live_s = live_sess_map.get(root_cid) or (live_sess_map.get(str(meta.get("parent_id") or "")) if is_sub else None) or live_sess_map.get(cid) or {}
    if live_s.get("project_id"):
        return (root_cid, str(live_s["project_id"]), str(live_s.get("project_name") or "Workspace"), str(live_s.get("workspace_path") or meta.get("workspace") or ""))
    root_meta = db_convs.get(root_cid, meta)
    pid, pname, wpath = resolve_canonical_project(root_meta, projects_map)
    return root_cid, pid, pname, wpath


def _normalize_project_sessions(sessions: list[dict[str, Any]], active_jobs: set[str], now_ts: float) -> list[dict[str, Any]]:
    """Normalize status, is_running, is_retired, and last_updated_ts across project session dicts."""
    from .sessions import normalize_session_run_state
    out: list[dict[str, Any]] = []
    for s in sessions:
        cid = str(s.get("conversation_id") or "")
        last_ts = float(s.get("last_updated_ts") or parse_iso_epoch(str(s.get("last_updated") or s.get("last_modified") or "")) or 0.0)
        is_ret = bool(s.get("is_retired") or str(s.get("status") or "").upper() == "RETIRED")
        has_job = bool(cid in active_jobs or s.get("has_active_job"))
        st, is_run = normalize_session_run_state(str(s.get("status") or "IDLE"), is_retired=is_ret, last_ts=last_ts, has_active_job=has_job, now_ts=now_ts)
        out.append({**s, "status": st, "is_running": is_run, "is_retired": is_ret, "has_active_job": has_job, "last_updated_ts": last_ts})
    return out


def build_fleet_project_index(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], live_sess_map: dict[str, dict[str, Any]],
    projects_map: dict[str, dict[str, Any]], tree_bundle: dict[str, Any], s_iso: str, e_iso: str,
    *, bg_dir: Path | None = None, brain_dir: Path | None = None, demo_mode: bool = False, ledger: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute workstation-wide window steps, retail micros, color_slots, session count, and latest session ID."""
    from .sessions import load_active_job_cids
    active_jobs, now_ts = load_active_job_cids(bg_dir), time.time()
    proj_steps: dict[str, int] = {}; proj_retail: dict[str, int] = {}; proj_meta: dict[str, dict[str, Any]] = {}
    proj_sessions: dict[str, list[dict[str, Any]]] = {}; proj_seen_cids: dict[str, set[str]] = {}
    for tp in tree_bundle.get("projects") or []:
        if not (pid := str(tp.get("project_id") or "")): continue
        ws_list = list(dict.fromkeys([str(w) for w in (tp.get("workspaces") or ()) if w] + [str(w) for w in ((projects_map.get(pid) or {}).get("workspace_paths") or ()) if w]))
        proj_sessions[pid] = list(tp.get("sessions") or [])
        proj_seen_cids[pid] = {str(s.get("conversation_id") or "") for s in proj_sessions[pid] if s.get("conversation_id")}
        proj_meta[pid] = {"project_id": pid, "project_name": str(tp.get("project_name") or pid), "workspace_path": str(ws_list[0] if ws_list else ""), "workspaces": ws_list, "staged_count": int(tp.get("staged_count") or 0), "in_work_handoff_count": int(tp.get("in_work_handoff_count") or 0), "completed_count": int(tp.get("completed_count") or 0), "staged_handoffs": list(tp.get("staged_handoffs") or []), "running_count": int(tp.get("running_count") or 0)}

    for cid, cdata in conv_cache.items():
        _, pid, pname, wpath = resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)
        proj_steps[pid] = proj_steps.get(pid, 0) + sum(cnt for ds, cnt in (cdata.get("day_steps") or {}).items() if s_iso <= ds <= e_iso)
        cost_src = (cdata.get("slot_1h_cost_micros") if "slot_1h_cost_micros" in cdata else None) or cdata.get("day_cost_micros") or {}
        proj_retail[pid] = proj_retail.get(pid, 0) + sum(int(cm or 0) for sk, cm in cost_src.items() if s_iso <= str(sk)[:10] <= e_iso)
        cur = proj_meta.setdefault(pid, {"project_id": pid, "project_name": pname, "workspace_path": wpath, "workspaces": [wpath] if wpath else [], "staged_count": 0, "in_work_handoff_count": 0, "completed_count": 0, "staged_handoffs": [], "running_count": 0})
        if wpath:
            if not cur.get("workspace_path"): cur["workspace_path"] = wpath
            if wpath not in cur["workspaces"]: cur["workspaces"].append(wpath)
        if not (m := db_convs.get(cid) or {}).get("is_subagent") and cid not in proj_seen_cids.get(pid, set()):
            proj_seen_cids.setdefault(pid, set()).add(cid)
            proj_sessions.setdefault(pid, []).append({"conversation_id": cid, "title": str(m.get("title") or ""), "status": str(m.get("status") or "IDLE"), "is_retired": bool(m.get("is_retired")), "last_updated": str(m.get("last_modified") or ""), "last_updated_ts": float(m.get("last_updated_ts") or 0.0)})

    for cid, meta in db_convs.items():
        if meta.get("is_subagent") and cid not in conv_cache and int(meta.get("step_count") or 0) > 0:
            d_str, _, _ = to_1h_slot(str(meta.get("last_modified") or ""), time.time())
            if len(d_str) == 10 and s_iso <= d_str <= e_iso:
                _, pid, pname, wpath = resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)
                proj_steps[pid] = proj_steps.get(pid, 0) + int(meta["step_count"])
                cur = proj_meta.setdefault(pid, {"project_id": pid, "project_name": pname, "workspace_path": wpath, "workspaces": [wpath] if wpath else [], "staged_count": 0, "in_work_handoff_count": 0, "completed_count": 0, "staged_handoffs": [], "running_count": 0})
                if wpath and wpath not in cur["workspaces"]: cur["workspaces"].append(wpath)

    for cid, entry in ((ledger or {}).get("conversations") or {}).items():
        if cid in conv_cache or not isinstance(entry, dict):
            continue
        pid = str(entry.get("project_id") or "") or resolve_canonical_project(entry, projects_map)[0]
        in_win = [mv for ds, dmap in (entry.get("by_date_model") or {}).items() if s_iso <= ds <= e_iso and isinstance(dmap, dict) for mv in dmap.values() if isinstance(mv, dict)]
        if in_win:
            proj_steps[pid] = proj_steps.get(pid, 0) + sum(int(mv.get("steps") or 0) for mv in in_win)
            proj_retail[pid] = proj_retail.get(pid, 0) + sum(int(mv.get("cost_usd_micros") or 0) for mv in in_win)

    relay_signals = read_relay_cockpit_signals(bg_dir=bg_dir)
    for pid, meta in proj_meta.items():
        for pw in ((projects_map.get(pid) or {}).get("workspace_paths") or ()):
            if pw and str(pw) not in meta["workspaces"]: meta["workspaces"].append(str(pw))
        if not meta.get("workspace_path") and meta["workspaces"]: meta["workspace_path"] = meta["workspaces"][0]
        norm_sess = _normalize_project_sessions(proj_sessions.get(pid, []), active_jobs, now_ts)
        meta["running_count"] = sum(1 for s in norm_sess if s.get("is_running"))
        enriched = enrich_cockpit_project_entry({**meta, "sessions": norm_sess}, ws_paths=meta["workspaces"], bg_dir=bg_dir, brain_dir=brain_dir, relay_signals=relay_signals, demo_mode=demo_mode)
        for k in ("slug", "repo_provider", "repo_label", "repo_url", "active_staged_handoffs", "unread_relays", "capture_count", "working_on_now", "git_summary"):
            meta[k] = enriched[k]

    ranked = sorted((pid for pid, st in proj_steps.items() if st > 0), key=lambda pid: (-proj_steps[pid], -(proj_meta.get(pid) or {}).get("running_count", 0), -(proj_meta.get(pid) or {}).get("staged_count", 0), pid))
    color_slots = {pid: idx for idx, pid in enumerate(ranked[:10])}
    seen_cids: set[str] = set()
    latest_cid, latest_ts = "", -1.0
    for tp in tree_bundle.get("projects") or []:
        for s in tp.get("sessions") or []:
            if scid := str(s.get("conversation_id") or ""):
                seen_cids.add(scid)
                if (ts := float(s.get("last_updated_ts") or 0.0)) > latest_ts: latest_ts, latest_cid = ts, scid
    return {
        "fleet_window_steps": sum(proj_steps.values()), "fleet_retail_micros": sum(proj_retail.values()),
        "proj_steps": proj_steps, "proj_retail_micros": proj_retail, "color_slots": color_slots,
        "proj_meta": proj_meta, "total_sessions_count": len(seen_cids), "latest_session_id": latest_cid,
    }


def resolve_target_project_id(raw_pid: str, proj_meta: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]]) -> str:
    """Resolve user-supplied project_id cleanly against known project IDs, slugs, or workspace paths."""
    q = (raw_pid or "").strip()
    if not q or q in proj_meta: return q
    q_low = q.lower()
    for pid, meta in proj_meta.items():
        if pid.lower() == q_low or str(meta.get("project_name") or "").lower() == q_low: return pid
        wp = str(meta.get("workspace_path") or "").rstrip("/")
        if wp and (wp.lower() == q_low or normalize_workspace_name(wp).lower() == q_low or f"ws:{normalize_workspace_name(wp).lower()}" == q_low): return pid
    for pid, pinfo in projects_map.items():
        if pid.lower() == q_low or str(pinfo.get("name") or "").lower() == q_low: return pid
    return q


def filter_project_conversations(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]],
    live_sess_map: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]], target_pid: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Filter conv_cache and db_convs strictly to main chats and subagents belonging to target_pid."""
    f_cache = {cid: cdata for cid, cdata in conv_cache.items() if resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)[1] == target_pid}
    f_db = {cid: meta for cid, meta in db_convs.items() if resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)[1] == target_pid}
    return f_cache, f_db


def _copy_health_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-safe copy of a code_health payload so callers cannot mutate cached entries."""
    out = dict(payload)
    for k in ("modules", "watchlist_and_exceptions"):
        if isinstance(payload.get(k), list): out[k] = [dict(m) if isinstance(m, dict) else m for m in payload[k]]
    if isinstance(payload.get("syntax_errors"), dict): out["syntax_errors"] = dict(payload["syntax_errors"])
    return out


def _evict_project_health_cache(cache_key: str) -> None:
    """Remove a missing or unreadable workspace entry from _PROJECT_HEALTH_CACHE."""
    if cache_key:
        with _PROJECT_HEALTH_CACHE_LOCK: _PROJECT_HEALTH_CACHE.pop(cache_key, None)


def _walk_workspace_code_health(resolved: Path) -> dict[str, Any]:
    """Walk up to 300 code files inside resolved workspace directory and score <=500L/650L budget."""
    modules: list[dict[str, Any]] = []
    compliant = warning = violations = total_lines = 0
    stack: list[Path] = [resolved]
    while stack and len(modules) < 300:
        cur = stack.pop()
        try: entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError: continue
        for entry in entries:
            if entry.is_symlink(): continue
            if entry.is_dir():
                if entry.name not in SKIP_CODE_DIRS and not entry.name.startswith("."): stack.append(entry)
                continue
            if entry.suffix.lower() not in CODE_EXTS or is_sensitive_filename(entry.name): continue
            try:
                if entry.stat().st_size > 1_000_000: continue
                lcnt = len(entry.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError: continue
            status = "compliant" if lcnt <= 500 else ("warning" if lcnt <= 650 else "violation")
            compliant += int(status == "compliant"); warning += int(status == "warning"); violations += int(status == "violation")
            total_lines += lcnt
            modules.append({"name": entry.relative_to(resolved).as_posix(), "lines": lcnt, "status": status})
            if len(modules) >= 300: break
    modules.sort(key=lambda m: (-m["lines"], m["name"]))
    return {
        "available": True, "workspace_path": str(resolved), "target_lines": 500, "ceiling_lines": 650,
        "total_modules": len(modules), "compliant_500": compliant, "warning_501_650": warning,
        "violations_over_650": violations, "ceiling_pass": violations == 0, "total_lines": total_lines, "modules": modules[:15],
    }


def _schedule_project_health_refresh(workspace_path: str, cache_key: str) -> None:
    """Spawn a daemon thread to refresh an expired cached workspace code_health entry."""
    with _PROJECT_HEALTH_CACHE_LOCK:
        if cache_key in _PROJECT_HEALTH_REFRESHING: return
        _PROJECT_HEALTH_REFRESHING.add(cache_key)
    def _worker() -> None:
        try: scan_project_code_health(workspace_path, force_refresh=True)
        except Exception: pass
        finally:
            with _PROJECT_HEALTH_CACHE_LOCK: _PROJECT_HEALTH_REFRESHING.discard(cache_key)
    try: threading.Thread(target=_worker, daemon=True).start()
    except Exception:
        with _PROJECT_HEALTH_CACHE_LOCK: _PROJECT_HEALTH_REFRESHING.discard(cache_key)


def scan_project_code_health(workspace_path: str, *, force_refresh: bool = False, allow_stale: bool = False) -> dict[str, Any]:
    """Inspect <=500L / 650L modular line budget for a workspace_path with 300s RAM cache."""
    wp = (workspace_path or "").strip()
    if not wp: return {"available": False, "workspace_path": "", "reason": "No workspace path linked"}
    root = Path(wp).expanduser()
    if not root.is_dir():
        try: _evict_project_health_cache(str(root.resolve()))
        except Exception: pass
        return {"available": False, "workspace_path": wp, "reason": "Workspace directory not present on local disk"}
    try: resolved = root.resolve(); cache_key = str(resolved)
    except Exception: return {"available": False, "workspace_path": wp, "reason": "Workspace path unreadable"}

    now_mono, stale_payload = time.monotonic(), None
    with _PROJECT_HEALTH_CACHE_LOCK:
        gen_before = _PROJECT_HEALTH_CACHE_GEN
        if not force_refresh and (entry := _PROJECT_HEALTH_CACHE.get(cache_key)) is not None:
            cached_ts, cached_payload = entry
            if (now_mono - cached_ts) < _PROJECT_HEALTH_CACHE_TTL: return _copy_health_payload(cached_payload)
            if allow_stale: stale_payload = _copy_health_payload(cached_payload)
    if stale_payload is not None:
        _schedule_project_health_refresh(cache_key, cache_key)
        return stale_payload

    try:
        repo_root = resolve_source_repo_root(__file__)
        if repo_root is not None and resolved == repo_root.resolve():
            import agy_nexus.code_health as _ch
            cached_fn, hyg = getattr(_ch, "get_code_health_summary_cached", None), None
            if callable(cached_fn):
                kw: dict[str, Any] = {}
                try:
                    params = inspect.signature(cached_fn).parameters
                    if "allow_stale" in params: kw = {"allow_stale": allow_stale, **({"max_stale_s": 300.0} if "max_stale_s" in params else {})}
                except Exception: pass
                hyg = (cached_fn(**kw) or {}).get("modular_hygiene")
            if not isinstance(hyg, dict): hyg = _ch.get_modular_hygiene_summary()
            payload = {"available": True, "workspace_path": cache_key, **hyg, "modules": (hyg.get("modules") or [])[:15]}
        else:
            payload = _walk_workspace_code_health(resolved)
    except Exception:
        _evict_project_health_cache(cache_key)
        return {"available": False, "workspace_path": wp, "reason": "Workspace path unreadable"}

    with _PROJECT_HEALTH_CACHE_LOCK:
        if _PROJECT_HEALTH_CACHE_GEN == gen_before: _PROJECT_HEALTH_CACHE[cache_key] = (time.monotonic(), _copy_health_payload(payload))
    return payload


def _resolve_session_model_pool(s: dict[str, Any], specs: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """Resolve a session's dominant canonical model_key and pool ('google' | 'partner' | 'api')."""
    raw_mk = str(s.get("dominant_model_key") or s.get("model_key") or "").strip()
    if not raw_mk:
        best_k, best_w = "", 0.0
        for mm in (s.get("model_cost_micros"), s.get("model_splits")):
            if not isinstance(mm, dict) or not mm: continue
            for k, v in mm.items():
                rv = (v.get("cost_micros") or v.get("est_cost_usd") or v.get("tokens") or v.get("steps")) if isinstance(v, dict) else v
                if (w := 0.0 if isinstance(rv, bool) else float(rv or 0.0)) > best_w: best_k, best_w = str(k), w
            if best_w > 0.0: break
        raw_mk = best_k
    mk = classify_model_key(raw_mk) if raw_mk else "hydrogen"
    row_pk = str(s.get("dominant_pool") or s.get("pool_key") or "").strip().lower()
    spec_pk = str((specs.get(mk) or {}).get("pool_key") or "").strip().lower()
    if s.get("is_direct_api") or float(s.get("direct_api_usd") or 0.0) > 0.0 or int(s.get("direct_api_micros") or 0) > 0 or row_pk in ("api", "gpt_oss", "direct_api") or spec_pk in ("api", "gpt_oss", "direct_api"):
        return mk, "api"
    return mk, ("google" if (row_pk or spec_pk or "google") == "google" else "partner")


def build_project_sessions_series(
    pb: dict[str, Any] | None, labels: list[str], groups: list[list[str]], step_h: int, res_lbl: str,
    s1_sess_steps: dict[str, dict[str, int]], s1_sess_toks: dict[str, dict[str, int]],
    s1_sess_cost: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    """Assemble Project Sessions (Daily) stacked bar layers (steps, tokens, USD) and Session Roster rows."""
    sessions_raw, specs = list((pb or {}).get("sessions") or []), get_model_specs_map()
    proj_win_steps = max(1, sum(int(s.get("window_steps") or 0) for s in sessions_raw))
    sessions_raw.sort(key=lambda s: (-int(s.get("window_steps") or 0), not bool(s.get("is_running")), -float(s.get("last_updated_ts") or 0.0), -int(s.get("step_count") or 0)))

    active_sess = [s for s in sessions_raw if int(s.get("window_steps") or 0) > 0]
    plot_sess = active_sess[:11] if len(active_sess) > 12 else active_sess
    ovf_sess = active_sess[11:] if len(active_sess) > 12 else []

    keys, layers, token_layers, cost_layers, labels_map, colors_map = [], {}, {}, {}, {}, {}
    n_bins, cost_map, slot_idx = len(groups), s1_sess_cost or {}, {s: idx for idx, g in enumerate(groups) for s in g}
    for idx, s in enumerate(plot_sess):
        cid = str(s.get("conversation_id") or "")
        keys.append(cid)
        layers[cid], token_layers[cid], cost_layers[cid] = _sum_slots(s1_sess_steps.get(cid, {}), groups, slot_idx), _sum_slots(s1_sess_toks.get(cid, {}), groups, slot_idx), _sum_slots_usd(cost_map.get(cid, {}), groups, slot_idx)
        labels_map[cid], colors_map[cid] = str(s.get("title") or cid[:8]), idx
    if ovf_sess:
        ovf_st, ovf_tk, ovf_cs = [0] * n_bins, [0] * n_bins, [0.0] * n_bins
        for s in ovf_sess:
            cid = str(s.get("conversation_id") or "")
            ovf_st = [a + b for a, b in zip(ovf_st, _sum_slots(s1_sess_steps.get(cid, {}), groups, slot_idx))]
            ovf_tk = [a + b for a, b in zip(ovf_tk, _sum_slots(s1_sess_toks.get(cid, {}), groups, slot_idx))]
            ovf_cs = [round(a + b, 4) for a, b in zip(ovf_cs, _sum_slots_usd(cost_map.get(cid, {}), groups, slot_idx))]
        keys.append("__other_sessions__")
        layers["__other_sessions__"], token_layers["__other_sessions__"], cost_layers["__other_sessions__"] = ovf_st, ovf_tk, ovf_cs
        labels_map["__other_sessions__"], colors_map["__other_sessions__"] = f"Other ({len(ovf_sess)} sessions)", 11

    roster: list[dict[str, Any]] = []
    session_pools: dict[str, str] = {}
    for s in sessions_raw:
        cid = str(s.get("conversation_id") or "")
        w_st, w_cm = int(s.get("window_steps") or 0), int(s.get("window_cost_micros") or 0)
        last_iso = str(s.get("last_updated") or "")
        last_ts = float(s.get("last_updated_ts") or 0.0) or parse_iso_epoch(last_iso)
        rel_age = str(s.get("relative_age") or "") or (format_relative_age(last_iso, last_ts) if last_ts > 0 else "recent")
        dom_mk, dom_pool = _resolve_session_model_pool(s, specs)
        if cid: session_pools[cid] = dom_pool
        roster.append({
            "conversation_id": cid, "short_id": cid[:8], "title": str(s.get("title") or cid[:8]),
            "status": str(s.get("status") or "IDLE"), "is_running": bool(s.get("is_running")), "is_pinned": bool(s.get("is_pinned")),
            "is_retired": bool(s.get("is_retired") or str(s.get("status") or "").upper() == "RETIRED"),
            "share_pct": round((w_st / proj_win_steps) * 100.0, 1) if w_st > 0 else 0.0, "window_steps": w_st,
            "window_tokens": int(s.get("window_tokens") or 0), "window_cost_micros": w_cm, "window_cost_usd": round(w_cm / 1_000_000.0, 4),
            "step_count": int(s.get("step_count") or 0), "subagent_runs": int(s.get("subagent_runs") or 0),
            "has_last_24h": bool(s.get("has_last_24h")), "last_24h_steps": s.get("last_24h_steps"), "last_24h_tokens": s.get("last_24h_tokens"),
            "last_24h_cost_usd": s.get("last_24h_cost_usd"), "last_updated": last_iso, "last_updated_ts": last_ts,
            "relative_age": rel_age, "color_slot": colors_map.get(cid, -1), "dominant_model_key": dom_mk, "dominant_pool": dom_pool,
        })
    if ovf_sess: session_pools["__other_sessions__"] = "other"

    return {
        "dates": labels, "step_hours": step_h, "resolution": res_lbl, "keys": keys,
        "layers": layers, "token_layers": token_layers, "cost_layers": cost_layers,
        "labels": labels_map, "colors": colors_map, "session_pools": session_pools, "sessions": roster,
    }


def build_project_scope_payload(
    target_pid: str, proj_meta: dict[str, Any], fleet_idx: dict[str, Any], pb: dict[str, Any] | None,
    win_steps: int, win_tokens: int, active_days: int, *, win_cost_micros: int = 0, allow_stale_health: bool = False,
    bg_dir: Path | None = None, brain_dir: Path | None = None, relay_signals: dict[str, Any] | None = None, demo_mode: bool = False,
) -> dict[str, Any]:
    """Build project_scope metadata (workstation share, 700-step context budget, handoff counts, code health, cockpit)."""
    from .sessions import load_active_job_cids
    sessions = _normalize_project_sessions(list((pb or {}).get("sessions") or proj_meta.get("sessions") or []), load_active_job_cids(bg_dir), time.time())
    running_s = [s for s in sessions if s.get("is_running")]
    pool_for_budget = running_s or sessions
    top_sess = max(pool_for_budget, key=lambda s: int(s.get("step_count") or 0)) if pool_for_budget else None
    max_steps, fleet_steps = (int(top_sess.get("step_count") or 0) if top_sess else 0), int(fleet_idx.get("fleet_window_steps") or 0)
    ws_path = str(proj_meta.get("workspace_path") or (sessions[0].get("workspace_path") if sessions else "") or "")
    ws_list = list(dict.fromkeys([str(w) for w in (proj_meta.get("workspaces") or ()) if w] + ([ws_path] if ws_path else [])))
    act_cnt, tot_cnt, run_cnt = sum(1 for s in sessions if int(s.get("window_steps") or 0) > 0), len(sessions), len(running_s)
    cockpit = enrich_cockpit_project_entry({**proj_meta, "project_id": target_pid, "workspace_path": ws_path, "workspaces": ws_list, "sessions": sessions}, ws_paths=ws_list, bg_dir=bg_dir, brain_dir=brain_dir, relay_signals=relay_signals, demo_mode=demo_mode)
    compact_sessions = [{
        "conversation_id": cid, "short_id": cid[:8], "title": str(s.get("title") or cid[:8]), "step_count": int(s.get("step_count") or 0),
        "status": str(s.get("status") or "IDLE"), "is_running": bool(s.get("is_running")),
        "relative_age": str(s.get("relative_age") or "") or (format_relative_age(str(s.get("last_updated") or ""), float(s.get("last_updated_ts") or 0.0)) if float(s.get("last_updated_ts") or 0.0) > 0 else ""),
    } for s in sessions[:25] if (cid := str(s.get("conversation_id") or ""))]
    return {
        "project_id": target_pid, "project_name": str(proj_meta.get("project_name") or target_pid), "slug": cockpit["slug"], "workspace_path": ws_path,
        "workspaces": ws_list, "color_slot": (fleet_idx.get("color_slots") or {}).get(target_pid, 0), "fleet_window_steps": fleet_steps,
        "share_of_workstation_pct": round((win_steps / max(1, fleet_steps)) * 100.0, 1) if fleet_steps > 0 else 0.0,
        "total_sessions": tot_cnt, "active_sessions_count": act_cnt, "running_count": run_cnt, "idle_count": max(0, tot_cnt - run_cnt),
        "avg_tokens_per_session": round(win_tokens / max(1, act_cnt or tot_cnt)), "window_cost_micros": int(win_cost_micros), "window_cost_usd": round(int(win_cost_micros) / 1_000_000.0, 2),
        "staged_count": int(proj_meta.get("staged_count") or 0), "in_work_handoff_count": int(proj_meta.get("in_work_handoff_count") or 0),
        "completed_count": int(proj_meta.get("completed_count") or 0), "staged_handoffs": list(proj_meta.get("staged_handoffs") or [])[:10], "active_days": active_days,
        "repo_provider": cockpit["repo_provider"], "repo_label": cockpit["repo_label"], "repo_url": cockpit["repo_url"],
        "active_staged_handoffs": cockpit["active_staged_handoffs"], "unread_relays": cockpit["unread_relays"], "capture_count": cockpit["capture_count"],
        "working_on_now": cockpit["working_on_now"], "git_summary": cockpit["git_summary"], "sessions": compact_sessions,
        "context_budget": {"max_session_steps": max_steps, "rollover_seam_steps": ROLLOVER_SEAM_STEPS, "budget_pct": round((max_steps / ROLLOVER_SEAM_STEPS) * 100.0, 1), "top_session_id": str(top_sess.get("conversation_id") or "") if top_sess else "", "top_session_title": str(top_sess.get("title") or "") if top_sess else "", "running_count": run_cnt, "idle_count": max(0, tot_cnt - run_cnt)},
        "code_health": scan_project_code_health(ws_path, allow_stale=allow_stale_health),
    }


def compact_project_hierarchy_sessions(project_hierarchy: dict[str, Any]) -> None:
    """Strip per-session steps_series/tokens_series/cost_series arrays from Whole-Fleet project_hierarchy to reduce payload size."""
    if not isinstance(project_hierarchy, dict): return
    groups = [*(project_hierarchy.get("top_projects") or []), *(project_hierarchy.get("idle_projects") or [])]
    if isinstance(project_hierarchy.get("other_projects"), dict): groups.append(project_hierarchy["other_projects"])
    for pg in (g for g in groups if isinstance(g, dict)):
        pg.pop("overflow_sessions_series", None)
        for s in (x for x in (pg.get("sessions") or ()) if isinstance(x, dict)):
            s.pop("steps_series", None); s.pop("tokens_series", None); s.pop("cost_series", None)


def sync_project_pool_and_scope(
    bundle: dict[str, Any], p_hier: dict[str, Any] | None, root_sess_stats: dict[str, dict[str, Any]] | None = None,
    *, compute_fn: Any = None, model_rows: list[dict[str, Any]] | None = None,
) -> None:
    """Enrich project_hierarchy with 3-pool splits and mirror pool/workload views onto scoped project_scope."""
    rss = root_sess_stats if isinstance(root_sess_stats, dict) else {}
    top_list = [p for p in ((p_hier or {}).get("top_projects") or ()) if isinstance(p, dict)]
    other = p_hier.get("other_projects") if isinstance(p_hier, dict) and isinstance(p_hier.get("other_projects"), dict) else None
    proj_rows = [*top_list, *([other] if other is not None else ())]
    if proj_rows and compute_fn is not None:
        tmp_attached: list[dict[str, Any]] = []
        def _sess_mcost(sess_iter: Any) -> dict[str, float]:
            acc: dict[str, float] = {}
            for s in sess_iter or ():
                if not isinstance(s, dict): continue
                rs = rss.get(str(s.get("conversation_id") or "")) or {}
                if isinstance(mm := (s.get("model_cost_micros") or s.get("model_splits") or rs.get("model_cost_micros") or rs.get("model_splits")), dict):
                    for mk, v in mm.items():
                        rv = (v.get("cost_micros") or v.get("est_cost_usd") or v.get("tokens") or v.get("steps")) if isinstance(v, dict) else v
                        if (amt := 0.0 if isinstance(rv, bool) else float(rv or 0.0)) > 0.0: acc[str(mk)] = acc.get(str(mk), 0.0) + amt
            return acc
        for p in top_list:
            if "model_cost_micros" not in p and (mc := _sess_mcost(p.get("sessions"))): p["model_cost_micros"] = mc; tmp_attached.append(p)
        if other is not None:
            if "model_cost_micros" not in other and (mc := _sess_mcost(other.get("sessions"))): other["model_cost_micros"] = mc; tmp_attached.append(other)
            for cp in (cp for cp in (other.get("projects") or ()) if isinstance(cp, dict) and "model_cost_micros" not in cp):
                if (cpid := str(cp.get("project_id") or "")) and (mc := _sess_mcost(s for s in (other.get("sessions") or ()) if isinstance(s, dict) and str(s.get("project_id") or "") == cpid)):
                    cp["model_cost_micros"] = mc; tmp_attached.append(cp)
        for pr in [*proj_rows, *(list(other.get("projects") or ()) if other is not None else ())]:
            if isinstance(pr, dict) and not str(pr.get("slug") or "").strip():
                ws = [str(w) for w in (pr.get("workspaces") or ()) if w] or ([str(pr["workspace_path"])] if pr.get("workspace_path") else [])
                w0 = ws[0].rstrip("/") if ws else ""
                rs = (Path(w0).parent.name if "/worktrees/" in w0 else Path(w0).name) if w0 else str(pr.get("project_id") or pr.get("project_name") or "project").lower()
                pr["slug"] = re.sub(r"[^a-zA-Z0-9_-]+", "-", rs).strip("-")[:64] or "project"
        alloc_idx = (bundle.get("home_billing") or {}).get("fleet_alloc_index") if isinstance(bundle.get("home_billing"), dict) else None
        by_api = {str(k): round(float(v.get("direct_api_usd") or 0.0) * 1_000_000) for k, v in alloc_idx.items() if isinstance(v, dict)} if isinstance(alloc_idx, dict) and alloc_idx else None
        compute_fn(proj_rows, model_rows if model_rows is not None else (bundle.get("model_usage_vs_target") or []), by_proj_api_micros=by_api)
        for p in tmp_attached: p.pop("model_cost_micros", None)
    if isinstance(ps := bundle.get("project_scope"), dict):
        if not isinstance(bundle.get("subagent_list"), list): bundle["subagent_list"] = []
        ms = bundle.get("model_series") if isinstance(bundle.get("model_series"), dict) else {}
        if not isinstance(bundle.get("subagent_series"), dict):
            bundle["subagent_series"] = {"keys": [], "dates": list(ms.get("dates") or ()), "step_hours": ms.get("step_hours", 24), "layers": {}, "token_layers": {}, "cost_layers": {}, "resolution": str(ms.get("resolution") or "")}
        pb = bundle.get("project_billing") if isinstance(bundle.get("project_billing"), dict) else {}
        pb_match = next((p for p in top_list if p.get("project_id") == ps.get("project_id")), None) or {}
        if isinstance(p_bd := pb.get("pool_breakdown") or pb_match.get("pool_breakdown"), dict):
            ps["pool_breakdown"] = p_bd
            for k in ("google_pct", "partner_pct", "api_pct"): ps[k] = p_bd.get(k, 0.0)
        if isinstance(dcp := pb.get("daily_cost_by_pool") or bundle.get("daily_cost_by_pool"), dict): ps["daily_cost_by_pool"] = dcp
        ps.update({"subagent_list": bundle["subagent_list"], "subagent_series": bundle["subagent_series"], "model_usage_vs_target": bundle.get("model_usage_vs_target") or [], "model_series": ms})
