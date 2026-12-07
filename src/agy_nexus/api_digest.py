#!/usr/bin/env python3
"""agy_nexus.api_digest — Scheduled 2h–24h Gemini 4 Hydrogen API Digest & Zero-Cost Idle Gate.

Evaluates scoped rework hotspots, low-cache outliers, active-run vs startup-probe errors,
and full-ledger 0-call enabled MCPs on a user-set cadence (0=Off, 2/4/6/8/12/16/24h).
"""
from __future__ import annotations

import contextlib, errno, fcntl, hashlib, json, os, re, sys, tempfile, threading, time, urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator
import anyio
from agy_nexus import cloud_http, config as cfg, gemini_budget, gemini_key, relay_bus
from agy_nexus.budget_web_api import _read_body, _respond
from agy_nexus.digest_evidence import _attribute_mcp_call, _index_sessions, _parse_ledger_ts, collect_low_cache_outliers, collect_unused_mcp_servers, collect_window_hotspots, summarize_probe_vs_active, trim_insight_copy
from agy_nexus.digest_llm import DIGEST_MODEL_ID, DIGEST_MODEL_KEY, DIGEST_MODEL_LABEL, MAX_PROJECT_INSIGHTS, build_gemini_generate_payload, extract_gemini_text_and_usage, normalize_nullable_takeaway, parse_digest_response, sanitize_project_insights
from agy_nexus.hygiene import scrub_nxl_tokens
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header
from agy_nexus.wire_schemas import resolve_schema_data_dir

ALLOWED_CADENCES: tuple[int, ...] = (0, 2, 4, 6, 8, 12, 16, 24)
DEFAULT_CADENCE_HOURS = 12
DIGEST_STATE_FILENAME, DIGEST_LOCK_FILENAME, DIGEST_EVAL_LOCK_FILENAME = "api_digest_state.json", ".api_digest_state.json.lock", ".api_digest_eval.lock"
_ORIG_CFG_BG_DIR, _ORIG_CFG_DATA_DIR, _ORIG_CFG_CONFIG_DIR, _ORIG_HOME = cfg.AGY_BG_DIR, cfg.AGY_DATA_DIR, getattr(cfg, "AGY_CONFIG_DIR", Path.home() / ".gemini/config"), Path.home()
_EVAL_LOCKS_GUARD, _EVAL_LOCKS, _ASYNC_LOCK, _ASYNC_INFLIGHT = threading.Lock(), {}, threading.Lock(), set()
_SCHED_LOCK, _SCHED_THREAD, _SCHED_STOP_EVENT = threading.Lock(), None, None

def _iso_utc(epoch: float | None = None) -> str:
    return datetime.fromtimestamp(float(epoch) if epoch is not None else time.time(), tz=timezone.utc).isoformat().replace("+00:00", "Z")

def _parse_utc_epoch(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw.strip(): return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
    except ValueError: return None

def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    if bg_dir is not None: return Path(bg_dir).expanduser()
    if cfg.AGY_BG_DIR != _ORIG_CFG_BG_DIR: return Path(cfg.AGY_BG_DIR).expanduser()
    if env_bg := os.getenv("AGY_BG_DIR", "").strip(): return Path(env_bg).expanduser()
    if cfg.AGY_DATA_DIR != _ORIG_CFG_DATA_DIR: return Path(cfg.AGY_DATA_DIR).expanduser() / "sidecar_data" / "ag-bridge-bg"
    if env_data := os.getenv("AGY_DATA_DIR", "").strip(): return Path(env_data).expanduser() / "sidecar_data" / "ag-bridge-bg"
    if Path.home() != _ORIG_HOME: return Path.home() / ".gemini" / "antigravity" / "sidecar_data" / "ag-bridge-bg"
    return Path(cfg.AGY_BG_DIR).expanduser()

def _bg_lock_key(bg_dir: Path) -> str:
    try: return str(bg_dir.resolve())
    except OSError: return str(bg_dir)

def _get_eval_lock(bg_dir: Path) -> threading.Lock:
    key = _bg_lock_key(bg_dir)
    with _EVAL_LOCKS_GUARD:
        if (lock := _EVAL_LOCKS.get(key)) is None: lock = _EVAL_LOCKS[key] = threading.Lock()
        return lock

def _invalidate_web_stats_cache() -> None:
    mod = sys.modules.get("agy_nexus.web_routes")
    if mod is not None and hasattr(mod, "clear_web_stats_cache"):
        with contextlib.suppress(Exception): mod.clear_web_stats_cache()

def _cadence_label(hours: int) -> str:
    return "Off" if hours <= 0 else ("24h Nightly" if hours == 24 else f"{hours}h")

def _default_state() -> dict[str, Any]:
    return {"version": 1, "cadence_hours": DEFAULT_CADENCE_HOURS, "last_evaluated_at": None, "evaluated_at": None, "last_checked_at": None, "last_status": "never", "sessions_reviewed": 0, "cost_usd": 0.0, "cost_micros": 0, "rework_takeaway": "", "error_takeaway": None, "mcp_takeaway": "", "change_highlight": "", "project_insights": {}, "scoped_summaries": {}, "trigger_source": "", "last_scope_project_id": "", "last_scope_period": "", "rework_verdict": "", "top_error_pattern": None, "idle_mcp_summary": "", "idle_note": "", "last_fingerprint": "", "last_sessions_reviewed": 0, "last_error_events_count": 0, "last_latest_session_ts": 0.0, "last_latest_error_ts": 0.0}

def _sanitize_scoped_summaries(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict): return {}
    out: dict[str, dict[str, Any]] = {}
    for rk, rv in list(raw.items())[-12:]:
        if (sk := scrub_nxl_tokens(str(rk or "")).strip()[:165]) and "|" in sk and isinstance(rv, dict):
            out[sk] = {"rework_takeaway": trim_insight_copy(str(rv.get("rework_takeaway") or ""), 300), "error_takeaway": normalize_nullable_takeaway(rv.get("error_takeaway"), 300), "mcp_takeaway": trim_insight_copy(str(rv.get("mcp_takeaway") or ""), 300), "change_highlight": trim_insight_copy(str(rv.get("change_highlight") or ""), 200), "evaluated_at": str(rv.get("evaluated_at") or "").strip()[:64]}
    return out

def _normalize_state(raw: Any) -> dict[str, Any]:
    state = _default_state()
    if not isinstance(raw, dict): return state
    if not isinstance(cad := raw.get("cadence_hours"), bool) and isinstance(cad, int) and cad in ALLOWED_CADENCES: state["cadence_hours"] = cad
    for k in ("last_evaluated_at", "evaluated_at", "last_checked_at"):
        if isinstance(raw.get(k), str) and raw[k].strip(): state[k] = raw[k].strip()
    state["evaluated_at"] = state["last_evaluated_at"] = state["last_evaluated_at"] or state["evaluated_at"]
    if isinstance(raw.get("last_status"), str) and raw["last_status"].strip(): state["last_status"] = raw["last_status"].strip()[:40]
    for int_k in ("sessions_reviewed", "cost_micros", "last_sessions_reviewed", "last_error_events_count"):
        if not isinstance(v := raw.get(int_k), bool) and isinstance(v, (int, float)): state[int_k] = max(0, int(v))
    for flt_k in ("cost_usd", "last_latest_session_ts", "last_latest_error_ts"):
        if not isinstance(v := raw.get(flt_k), bool) and isinstance(v, (int, float)): state[flt_k] = max(0.0, float(v))
    rw = trim_insight_copy(str(raw.get("rework_takeaway") or raw.get("rework_verdict") or ""), 300)
    mcp = trim_insight_copy(str(raw.get("mcp_takeaway") or raw.get("idle_mcp_summary") or ""), 300)
    err = normalize_nullable_takeaway(raw.get("error_takeaway") if "error_takeaway" in raw else raw.get("top_error_pattern"), 300)
    state.update({"rework_takeaway": rw, "rework_verdict": rw, "mcp_takeaway": mcp, "idle_mcp_summary": mcp, "error_takeaway": err, "top_error_pattern": err, "change_highlight": trim_insight_copy(str(raw.get("change_highlight") or ""), 200), "idle_note": trim_insight_copy(str(raw.get("idle_note") or ""), 240), "last_fingerprint": scrub_nxl_tokens(str(raw.get("last_fingerprint") or "")).strip()[:64], "trigger_source": scrub_nxl_tokens(str(raw.get("trigger_source") or "")).strip()[:32], "last_scope_project_id": scrub_nxl_tokens(str(raw.get("last_scope_project_id") or "")).strip()[:120], "last_scope_period": scrub_nxl_tokens(str(raw.get("last_scope_period") or "")).strip()[:40], "project_insights": sanitize_project_insights(raw.get("project_insights")), "scoped_summaries": _sanitize_scoped_summaries(raw.get("scoped_summaries"))})
    return state

def _read_state_unlocked(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file(): return _default_state()
    try: return _normalize_state(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError): return _default_state()

def _write_atomic_600(path: Path, data: dict[str, Any]) -> None:
    if path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing to write symlinked digest state: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent), delete=False) as fh:
            tmp_path = fh.name
            os.chmod(tmp_path, 0o600); json.dump(data, fh, separators=(",", ":")); fh.flush(); os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600); os.replace(tmp_path, path); tmp_path = ""
    finally:
        if tmp_path:
            with contextlib.suppress(OSError): os.unlink(tmp_path)

@contextlib.contextmanager
def _locked_state(bg_dir: Path) -> Iterator[tuple[dict[str, Any], Path]]:
    bg_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path, lock_path = bg_dir / DIGEST_STATE_FILENAME, bg_dir / DIGEST_LOCK_FILENAME
    if state_path.is_symlink() or lock_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing to access symlinked digest store file: {state_path.name}")
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lock_fh:
        with contextlib.suppress(OSError): os.chmod(lock_path, 0o600)
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if state_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing to access symlinked digest store file: {state_path.name}")
            state = _read_state_unlocked(state_path)
            yield state, state_path
            _write_atomic_600(state_path, state)
        finally: fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

def _state_to_summary(state: dict[str, Any]) -> dict[str, Any]:
    cadence = int(state["cadence_hours"])
    last_eval, last_status = (state.get("last_evaluated_at") or state.get("evaluated_at") or None), str(state.get("last_status") or "never")
    rw = trim_insight_copy(str(state.get("rework_takeaway") or state.get("rework_verdict") or ""), 300)
    err = normalize_nullable_takeaway(state.get("error_takeaway") if "error_takeaway" in state else state.get("top_error_pattern"), 300)
    mcp = trim_insight_copy(str(state.get("mcp_takeaway") or state.get("idle_mcp_summary") or ""), 300)
    return {
        "cadence_hours": cadence, "allowed_cadences": list(ALLOWED_CADENCES), "cadence_label": _cadence_label(cadence),
        "last_evaluated_at": last_eval, "evaluated_at": last_eval, "last_checked_at": state.get("last_checked_at") or None,
        "last_status": last_status, "sessions_reviewed": int(state.get("sessions_reviewed") or 0), "cost_usd": round(float(state.get("cost_usd") or 0.0), 6),
        "model_key": DIGEST_MODEL_KEY, "model_label": DIGEST_MODEL_LABEL, "rework_takeaway": rw, "error_takeaway": err, "mcp_takeaway": mcp,
        "change_highlight": trim_insight_copy(str(state.get("change_highlight") or ""), 200), "project_insights": dict(state.get("project_insights") or {}), "scoped_summaries": dict(state.get("scoped_summaries") or {}),
        "trigger_source": str(state.get("trigger_source") or ""), "last_scope_project_id": str(state.get("last_scope_project_id") or ""),
        "last_scope_period": str(state.get("last_scope_period") or ""), "rework_verdict": rw, "top_error_pattern": err, "idle_mcp_summary": mcp,
        "skipped_idle": last_status == "skipped_idle", "idle_note": trim_insight_copy(str(state.get("idle_note") or ""), 240), "api_key_configured": gemini_key.is_gemini_key_configured(),
    }

def _attach_evidence_to_summary(summary: dict[str, Any], ev: dict[str, Any], *, project_id: str = "", period: str = "") -> dict[str, Any]:
    out = dict(summary)
    eff_pid, eff_period = str(ev.get("project_id") or project_id or "").strip(), str(ev.get("period") or period or out.get("last_scope_period") or "mtd").strip()
    pi_map = out.get("project_insights") if isinstance(out.get("project_insights"), dict) else {}
    ss_map = out.get("scoped_summaries") if isinstance(out.get("scoped_summaries"), dict) else {}
    scoped_pi = (pi_map.get(eff_pid) or pi_map.get(str(project_id or "").strip())) if eff_pid else None
    s_entry = ss_map.get(f"{eff_pid}|{eff_period}") or (ss_map.get(f"{str(project_id or '').strip()}|{eff_period}") if project_id else None)
    for src in (scoped_pi, s_entry):
        if not isinstance(src, dict): continue
        cap = 280 if src is scoped_pi else 300
        if rw := trim_insight_copy(str(src.get("rework_takeaway") or ""), cap): out["rework_takeaway"] = out["rework_verdict"] = rw
        if "error_takeaway" in src: out["error_takeaway"] = out["top_error_pattern"] = normalize_nullable_takeaway(src.get("error_takeaway"), cap)
        if mcp := trim_insight_copy(str(src.get("mcp_takeaway") or ""), cap): out["mcp_takeaway"] = out["idle_mcp_summary"] = mcp
        if ch := trim_insight_copy(str(src.get("change_highlight") or ""), 200): out["change_highlight"] = ch
        if ev_at := str(src.get("evaluated_at") or "").strip(): out["evaluated_at"] = out["last_evaluated_at"] = ev_at
    ps = ev.get("error_probe_split") or {}
    if int(ps.get("active_run_error_count") or ev.get("error_events_count") or 0) == 0 and int(ps.get("failed_tool_steps") or 0) == 0:
        out["error_takeaway"] = out["top_error_pattern"] = None
    out.update({"hotspots": list(ev.get("hotspots") or []), "unused_mcps": list(ev.get("unused_mcps") or []), "unused_count": int(ev["unused_count"] if ev.get("unused_count") is not None else len(ev.get("unused_mcps") or [])), "unused_schema_kb": round(float(ev.get("unused_schema_kb") or 0.0), 1), "low_cache_sessions": list(ev.get("low_cache_sessions") or []), "error_probe_split": dict(ps), "project_id": eff_pid, "period": eff_period})
    return out

def get_digest_summary(*, bg_dir: Path | None = None, data_dir: Path | None = None, project_id: str = "", period: str = "", window_evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return sanitized Gemini API Digest status merged with scoped deterministic window evidence."""
    eff_bg = _resolve_bg_dir(bg_dir)
    state = _read_state_unlocked(eff_bg / DIGEST_STATE_FILENAME)
    ev = window_evidence if isinstance(window_evidence, dict) else collect_digest_evidence(bg_dir=eff_bg, data_dir=data_dir, project_id=project_id, period=period)
    return _attach_evidence_to_summary(_state_to_summary(state), ev, project_id=project_id, period=period)

def set_digest_cadence(cadence_hours: int, *, bg_dir: Path | None = None, project_id: str = "", period: str = "") -> dict[str, Any]:
    """Validate and atomically persist digest cadence (0, 2, 4, 6, 8, 12, 16, 24) and return updated summary."""
    if isinstance(cadence_hours, bool) or not isinstance(cadence_hours, int) or cadence_hours not in ALLOWED_CADENCES:
        raise ValueError(f"cadence_hours must be one of {ALLOWED_CADENCES}.")
    eff_bg = _resolve_bg_dir(bg_dir)
    with _locked_state(eff_bg) as (state, _p): state["cadence_hours"] = cadence_hours
    _invalidate_web_stats_cache()
    return get_digest_summary(bg_dir=eff_bg, project_id=project_id, period=period)

def _read_json_safe(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file(): return {}
    try: return obj if isinstance(obj := json.loads(path.read_text(encoding="utf-8", errors="replace")), dict) else {}
    except (OSError, ValueError): return {}

def _resolve_config_dir(eff_data: Path) -> Path:
    if cfg.AGY_CONFIG_DIR != _ORIG_CFG_CONFIG_DIR: return Path(cfg.AGY_CONFIG_DIR).expanduser()
    if env_cfg := os.getenv("AGY_CONFIG_DIR", "").strip(): return Path(env_cfg).expanduser()
    if (eff_data.parent / "config" / "projects").is_dir(): return eff_data.parent / "config"
    if Path.home() != _ORIG_HOME: return Path.home() / ".gemini" / "config"
    with contextlib.suppress(OSError):
        if eff_data.resolve() == Path(cfg.AGY_DATA_DIR).expanduser().resolve(): return Path(cfg.AGY_CONFIG_DIR).expanduser()
    return eff_data.parent / "config"

def _load_lazy_ledger_context(eff_bg: Path, eff_data: Path, _data_dir: Path | None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    import agy_nexus.fleet_index as fi
    ledger = None
    if hasattr(fi, "get_or_load_ledger"):
        with contextlib.suppress(Exception): ledger = fi.get_or_load_ledger(bg_dir=eff_bg, data_dir=eff_data)
    if ledger is None:
        bg_key = _bg_lock_key(eff_bg)
        with fi._FLEET_LOCK: ledger = next((ldg for k, ldg in fi._FLEET_LEDGERS.items() if k[4] == bg_key), None)
    if ledger is not None:
        with ledger.lock:
            tb = ledger.tree_bundle or {}
            live_map = {str(s["conversation_id"]): s for tp in (tb.get("projects") or []) for s in (tp.get("sessions") or []) if s.get("conversation_id")}
            return dict(ledger.conv_cache), dict(ledger.db_convs), dict(ledger.projects_map), live_map, dict((ledger.error_events_cache or {}).get("conversations") or {})
    from agy_nexus.stats_series import load_projects_meta
    from agy_nexus.telemetry_scanner import CACHE_VERSION
    cache_doc = _read_json_safe(eff_bg / "nexus_stats_cache.json")
    conv_cache = (cache_doc.get("conversations") or {}) if cache_doc.get("cache_version") == CACHE_VERSION else {}
    err_convs = _read_json_safe(eff_bg / "error_scan_cache.json").get("conversations") or {}
    projects_map = load_projects_meta(_resolve_config_dir(eff_data))
    if not projects_map:
        proj_raw = _read_json_safe(eff_bg / "projects.json").get("projects")
        projects_map = {str(p["project_id"]): p for p in proj_raw if isinstance(p, dict) and p.get("project_id")} if isinstance(proj_raw, list) else {}
    db_convs: dict[str, dict[str, Any]] = {}
    if (db_p := eff_data / "conversation_summaries.db").is_file() and not db_p.is_symlink():
        from agy_nexus.stats_aggregator import load_db_conversations
        with contextlib.suppress(Exception): db_convs = load_db_conversations(db_p)
    return (conv_cache if isinstance(conv_cache, dict) else {}), db_convs, projects_map, {}, (err_convs if isinstance(err_convs, dict) else {})

def _collect_window_rework_snap(bundle: dict[str, Any] | None, conv_cache: dict[str, dict[str, Any]], eff_pid: str, id_map: dict[str, tuple[str, str, str]], s_iso: str, e_iso: str) -> tuple[int, float, dict[str, Any]]:
    latest_ts = max((float(c.get("mtime") or 0.0) for c in conv_cache.values() if isinstance(c, dict)), default=0.0)
    if isinstance(bundle, dict) and not conv_cache:
        kpis, rw = (bundle.get("kpis") or bundle.get("summary") or {}), (bundle.get("rework_summary") if isinstance(bundle.get("rework_summary"), dict) else {})
        return int(kpis.get("total_conversations") or 0), round(latest_ts, 3), {"edit_ops": int(rw.get("edit_ops") or 0), "unique_files_edited": int(rw.get("unique_files_edited") or 0), "rework_loops": int(rw.get("rework_loops") or 0), "failed_tool_steps": int(rw.get("failed_tool_steps") or 0), "sessions_with_edits": int(rw.get("sessions_with_edits") or 0), "total_steps": int(kpis.get("window_steps") or 0)}
    edit_ops = loops = failed = steps = sess_edits = active_cnt = 0
    for cid, c in conv_cache.items():
        if not isinstance(c, dict) or (eff_pid and id_map.get(cid, ("", "", ""))[1] != eff_pid): continue
        c_eo = sum(int(rw.get("edit_ops") or 0) for ds, rw in (c.get("day_rework") or {}).items() if s_iso <= ds <= e_iso and isinstance(rw, dict))
        for ds, rw in (c.get("day_rework") or {}).items():
            if s_iso <= ds <= e_iso and isinstance(rw, dict): loops += int(rw.get("rework_loops") or 0); failed += int(rw.get("failed_tool_steps") or 0)
        c_steps = sum(int(st_v or 0) for ds, st_v in (c.get("day_steps") or {}).items() if s_iso <= ds <= e_iso)
        edit_ops += c_eo; steps += c_steps; sess_edits += int(c_eo > 0); active_cnt += int(c_eo > 0 or c_steps > 0)
    bundle_cnt = int(((bundle or {}).get("kpis") or {}).get("total_conversations") or 0) if isinstance(bundle, dict) else 0
    return max(active_cnt, bundle_cnt), round(latest_ts, 3), {"edit_ops": edit_ops, "rework_loops": loops, "failed_tool_steps": failed, "sessions_with_edits": sess_edits, "total_steps": steps}

def _collect_scoped_errors(eff_bg: Path, err_convs: dict[str, Any], bundle: dict[str, Any] | None, error_summary: dict[str, Any] | None, hotspots: list[dict[str, Any]], start_ep: float, end_ep: float, eff_pid: str, target_cids: set[str]) -> tuple[int, float, list[dict[str, Any]], dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not (log_p := eff_bg / "error_events.jsonl").is_symlink() and log_p.is_file():
        with contextlib.suppress(OSError):
            for ln in log_p.read_text(encoding="utf-8", errors="replace").splitlines()[-5000:]:
                if ln.lstrip().startswith("{"):
                    with contextlib.suppress(ValueError):
                        if isinstance(obj := json.loads(ln), dict): events.append(obj)
    for cid, rec in err_convs.items():
        if isinstance(rec, dict) and isinstance(rec.get("events"), list) and (not eff_pid or cid in target_cids):
            events.extend({**ev, "conv_id": ev.get("conv_id") or cid} for ev in rec["events"] if isinstance(ev, dict))
    scoped, latest_ts = [], 0.0
    for ev in events:
        ep = _parse_ledger_ts(ev.get("ts") if ev.get("ts") is not None else ev.get("timestamp"))
        if ep <= 0.0 or not (start_ep <= ep <= end_ep): continue
        if eff_pid and not (((r_pid := str(ev.get("project_id") or "").strip()) and r_pid.lower() == eff_pid.lower()) or ((r_cid := str(ev.get("conv_id") or ev.get("conversation_id") or "").strip()) and r_cid in target_cids)): continue
        latest_ts = max(latest_ts, ep)
        scoped.append(ev)
    fs_samples = [{"project_name": h["project_name"], "session_short_id": h["session_short_id"], "module_label": h["module_label"], "failed_tool_steps": h["failed_steps"]} for h in hotspots if int(h.get("failed_steps") or 0) > 0]
    probe_split = summarize_probe_vs_active(scoped, failed_step_samples=fs_samples)
    cat_counts, cat_samples = dict(probe_split["active_by_category"]), {}
    for s in probe_split["active_samples"]:
        if (c := str(s.get("category") or "")) and (d := str(s.get("detail") or "")) and c not in cat_samples: cat_samples[c] = d
    es = error_summary if isinstance(error_summary, dict) else ((bundle.get("error_summary") if isinstance(bundle, dict) else None) or {})
    active_es = es.get("active_run_errors") if isinstance(es.get("active_run_errors"), dict) else {}
    active_cats = active_es.get("by_category")
    rows = [{"key": k, "count": v} for k, v in active_cats.items()] if isinstance(active_cats, dict) else (active_cats if isinstance(active_cats, list) else ())
    for row in rows:
        if isinstance(row, dict) and (ck := str(row.get("key") or "")) and (cnt := int(row.get("count") or 0)) > 0: cat_counts[ck] = max(cat_counts.get(ck, 0), cnt)
    genuine_cnt = max(int(probe_split["active_run_error_count"]), int(active_es.get("count") or es.get("total_genuine_errors") or 0))
    probe_split["active_run_error_count"] = genuine_cnt
    probe_split["failed_tool_steps"] = max(int(probe_split.get("failed_tool_steps") or 0), int(active_es.get("failed_tool_steps") or 0))
    top_errors = [{"category": k, "count": v, "sample": cat_samples.get(k, "")} for k, v in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
    return genuine_cnt, round(latest_ts, 3), top_errors, probe_split

def collect_digest_evidence(
    bundle: dict[str, Any] | Path | None = None, *, bg_dir: Path | None = None, data_dir: Path | None = None,
    project_id: str = "", period: str = "", start_d: date | None = None, end_d: date | None = None,
    conv_cache: dict[str, dict[str, Any]] | None = None, db_convs: dict[str, dict[str, Any]] | None = None,
    projects_map: dict[str, dict[str, Any]] | None = None, wire_telemetry: dict[str, Any] | None = None, error_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect scoped deterministic hotspots, low-cache outliers, error/probe splits, and full-ledger unused MCPs."""
    if isinstance(bundle, (Path, str)) and bg_dir is None: bg_dir, bundle = Path(bundle), None
    eff_bg, eff_period = _resolve_bg_dir(bg_dir), str(period or "").strip() or "mtd"
    eff_data = resolve_schema_data_dir(eff_bg, data_dir)
    from agy_nexus.stats import _resolve_window_bounds
    from agy_nexus.telemetry_scanner import DISPLAY_TZ
    if start_d is None or end_d is None:
        rs, re_d, *_ = _resolve_window_bounds(eff_period, "", "", 0, "", datetime.now(DISPLAY_TZ).date())
        start_d, end_d = start_d or rs, end_d or re_d
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    start_ep, end_ep = datetime.combine(start_d, datetime.min.time(), tzinfo=DISPLAY_TZ).timestamp(), datetime.combine(end_d, datetime.max.time(), tzinfo=DISPLAY_TZ).timestamp()
    if conv_cache is None or db_convs is None or projects_map is None:
        l_cc, l_db, l_pm, live_sess_map, err_convs = _load_lazy_ledger_context(eff_bg, eff_data, data_dir)
        eff_cc, eff_db, eff_pm = (l_cc if conv_cache is None else conv_cache), (l_db if db_convs is None else db_convs), (l_pm if projects_map is None else projects_map)
    else:
        eff_cc, eff_db, eff_pm, live_sess_map, err_convs = conv_cache, db_convs, projects_map, {}, (_read_json_safe(eff_bg / "error_scan_cache.json").get("conversations") or {})

    id_map, conv_pid, _, eff_pid = _index_sessions(set(eff_cc) | set(eff_db), eff_db, live_sess_map, eff_pm, project_id)
    target_cids = {cid for cid, pid in conv_pid.items() if eff_pid and pid == eff_pid}
    hs = collect_window_hotspots(eff_cc, eff_db, eff_pm, s_iso, e_iso, live_sess_map=live_sess_map, target_pid=eff_pid)
    lc = collect_low_cache_outliers(eff_cc, eff_db, eff_pm, s_iso, e_iso, live_sess_map=live_sess_map, target_pid=eff_pid, threshold_pct=80.0)
    wt = wire_telemetry if isinstance(wire_telemetry, dict) else ((bundle.get("wire_telemetry") if isinstance(bundle, dict) else None) or {})
    srv_list = wt.get("mcp_servers") or (wt.get("protocol_handshakes") or {}).get("mcp_servers") or wt.get("schema_servers")
    un = collect_unused_mcp_servers(eff_bg, eff_data, eff_cc, eff_db, eff_pm, s_iso, e_iso, start_ep, end_ep, live_sess_map=live_sess_map, target_pid=eff_pid, schema_servers=srv_list if isinstance(srv_list, list) else None)
    if isinstance(wt.get("recent_calls"), list) and un["unused_mcps"]:
        exact_low = {r["server"].lower(): r["server"] for r in un["unused_mcps"]}
        norm_it = sorted({r["server"].lower().replace("-", "_"): r["server"] for r in un["unused_mcps"]}.items(), key=lambda kv: -len(kv[0]))
        if hits := {h for r in wt["recent_calls"] if isinstance(r, dict) and (h := _attribute_mcp_call(str(r.get("server") or ""), str(r.get("tool") or ""), str(r.get("product") or ""), str(r.get("doorway") or ""), exact_low, norm_it))}:
            un["unused_mcps"] = [r for r in un["unused_mcps"] if r["server"] not in hits]
            un["unused_count"], un["unused_schema_kb"] = len(un["unused_mcps"]), round(sum(r["schema_kb"] for r in un["unused_mcps"]), 1)

    sess_rev, latest_sess_ts, rw_snap = _collect_window_rework_snap(bundle if isinstance(bundle, dict) else None, eff_cc, eff_pid, id_map, s_iso, e_iso)
    err_cnt, latest_err_ts, top_errors, probe_split = _collect_scoped_errors(eff_bg, err_convs, bundle if isinstance(bundle, dict) else None, error_summary, hs["hotspots"], start_ep, end_ep, eff_pid, target_cids)
    proj_slices = {pid: {"project_name": rows[0]["project_name"] if rows else pid, "rework_loops": int((hs.get("rework_loops_by_project") or {}).get(pid) or 0), "hotspots": rows, "low_cache_sessions": [c for c in lc["outliers"] if c.get("project_id") == pid]} for pid, rows in list((hs.get("hotspots_by_project") or {}).items())[:MAX_PROJECT_INSIGHTS]}
    idle_mcps = [r["server"] for r in un["unused_mcps"]]
    fp_payload = {"project_id": eff_pid, "period": eff_period, "sessions_reviewed": sess_rev, "latest_session_ts": latest_sess_ts, "error_events_count": err_cnt, "latest_error_ts": latest_err_ts, "rework_snapshot": rw_snap, "top_errors": top_errors, "idle_mcps": idle_mcps, "hotspots": hs["hotspots"], "low_cache_sessions": lc["outliers"], "unused_schema_kb": un["unused_schema_kb"]}
    return {"fingerprint": hashlib.sha256(json.dumps(fp_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:32], **fp_payload, "start_date": s_iso, "end_date": e_iso, "unused_mcps": un["unused_mcps"], "unused_count": un["unused_count"], "hotspots_by_project": hs["hotspots_by_project"], "error_probe_split": probe_split, "project_slices": proj_slices}

def _is_idle_since_last(state: dict[str, Any], ev: dict[str, Any]) -> tuple[bool, str]:
    if ev["sessions_reviewed"] == 0 and ev["error_events_count"] == 0: return True, "No sessions or errors recorded yet ($0.00 spent)."
    if not state.get("last_evaluated_at"): return False, ""
    if (str(ev.get("project_id") or ""), str(ev.get("period") or "")) != (str(state.get("last_scope_project_id") or ""), str(state.get("last_scope_period") or "")): return False, ""
    no_new = ev["fingerprint"] == state.get("last_fingerprint") or (ev["sessions_reviewed"] <= int(state.get("last_sessions_reviewed") or 0) and ev["error_events_count"] <= int(state.get("last_error_events_count") or 0) and ev["latest_session_ts"] <= float(state.get("last_latest_session_ts") or 0.0) and ev["latest_error_ts"] <= float(state.get("last_latest_error_ts") or 0.0))
    return (True, "Zero new sessions or errors since last digest ($0.00 spent).") if no_new else (False, "")

def _redact_secret_error(raw_msg: str, api_key: str = "") -> str:
    msg = str(raw_msg or "").replace(api_key, "[REDACTED]") if api_key else str(raw_msg or "")
    return re.sub(r"AIza[A-Za-z0-9_-]+", "[REDACTED]", re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", msg))

def _persist_skip_status(eff_bg: Path, status: str, now_iso: str, note: str, api_key: str = "", ev: dict[str, Any] | None = None, project_id: str = "", period: str = "") -> dict[str, Any]:
    clean_note = trim_insight_copy(_redact_secret_error(note, api_key), 240)
    with _locked_state(eff_bg) as (state, _p):
        state["last_checked_at"], state["last_status"], state["idle_note"] = now_iso, status, clean_note
        summary = _state_to_summary(state)
    _invalidate_web_stats_cache()
    if isinstance(ev, dict): summary = _attach_evidence_to_summary(summary, ev, project_id=project_id, period=period)
    return {**summary, "status": status, "skipped": True}

@contextlib.contextmanager
def _single_flight_eval(eff_bg: Path) -> Iterator[None]:
    t_lock = _get_eval_lock(eff_bg)
    eff_bg.mkdir(parents=True, exist_ok=True, mode=0o700)
    eval_lock_path = eff_bg / DIGEST_EVAL_LOCK_FILENAME
    if eval_lock_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked eval lock: {eval_lock_path.name}")
    with t_lock:
        fd = os.open(str(eval_lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "a+", encoding="utf-8") as fh:
            with contextlib.suppress(OSError): os.chmod(eval_lock_path, 0o600)
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try: yield
            finally: fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

def evaluate_digest_once(
    api_key: str | None = None, *, bundle: dict[str, Any] | None = None, force: bool = False,
    trigger_source: str | None = None, data_dir: Path | None = None, bg_dir: Path | None = None,
    quota_info: dict[str, Any] | None = None, project_id: str = "", period: str = "",
) -> dict[str, Any]:
    """Run one single-flight digest check/evaluation with idle gate, budget hold, settlement, and live notice."""
    eff_bg, eff_trigger = _resolve_bg_dir(bg_dir), str(trigger_source or ("manual" if force else "scheduled")).strip() or "scheduled"
    with _single_flight_eval(eff_bg):
        now_ep, state = time.time(), _read_state_unlocked(eff_bg / DIGEST_STATE_FILENAME)
        now_iso, cadence = _iso_utc(now_ep), int(state["cadence_hours"])
        if not force:
            if cadence <= 0: return {**_state_to_summary(state), "status": "off", "skipped": True}
            ref_ep = _parse_utc_epoch(state.get("last_checked_at")) or _parse_utc_epoch(state.get("last_evaluated_at"))
            if ref_ep is not None and (now_ep - ref_ep) < (cadence * 3600): return {**_state_to_summary(state), "status": "not_due", "skipped": True}
        ev = collect_digest_evidence(bundle, bg_dir=eff_bg, data_dir=data_dir, project_id=project_id, period=period)
        if not force and (idle := _is_idle_since_last(state, ev))[0]:
            return _persist_skip_status(eff_bg, "skipped_idle", now_iso, idle[1], ev=ev, project_id=project_id, period=period)
        eff_key = str(api_key).strip() if api_key is not None else gemini_key.resolve_gemini_api_key()[0]
        if not eff_key: return _persist_skip_status(eff_bg, "skipped_no_key", now_iso, "GEMINI_API_KEY not configured ($0.00 spent).", ev=ev, project_id=project_id, period=period)

        hold_id, settled = "", False
        try:
            gate = gemini_budget.acquire_start_gate(quota_info=quota_info, bg_dir=eff_bg)
            if not gate.get("ok"): return _persist_skip_status(eff_bg, "skipped_budget", now_iso, f"Skipped by budget governor ({gate.get('status', 'BUDGET_LOW')}; $0.00 spent).", eff_key, ev=ev, project_id=project_id, period=period)
            hold_id = str(gate["hold_id"])
            raw_txt, usage = extract_gemini_text_and_usage(cloud_http.post_gemini_generate(DIGEST_MODEL_ID, build_gemini_generate_payload(ev)))
            parsed = parse_digest_response(raw_txt)
            settled_micros = gemini_budget.settle_spend(hold_id, model_key=DIGEST_MODEL_KEY, usage=usage, kind="api_digest", bg_dir=eff_bg)
            settled = True
            if settled_micros is None:
                from agy_nexus.model_pricing import compute_step_cost_micros
                p_tok, c_tok = usage["prompt_tokens"], min(usage["prompt_tokens"], usage["cached_tokens"])
                settled_micros = compute_step_cost_micros(DIGEST_MODEL_KEY, time.strftime("%Y-%m-%d"), p_tok - c_tok, c_tok, usage["output_tokens"] + usage["thinking_tokens"], bg_dir=eff_bg)
        except Exception as exc:
            return _persist_skip_status(eff_bg, "error", now_iso, _redact_secret_error(f"Digest evaluation failed: {exc}", eff_key), eff_key, ev=ev, project_id=project_id, period=period)
        finally:
            if hold_id and not settled:
                with contextlib.suppress(Exception): gemini_budget.release_hold(hold_id, bg_dir=eff_bg)

        rw, err, mcp = parsed["rework_takeaway"], parsed["error_takeaway"], parsed["mcp_takeaway"]
        eff_pid, eff_period = str(ev.get("project_id") or project_id or "").strip(), str(ev.get("period") or period or "").strip()
        with _locked_state(eff_bg) as (cur, _p):
            merged_pi = dict(cur.get("project_insights") or {})
            for pk, pv in parsed["project_insights"].items(): merged_pi.pop(pk, None); merged_pi[pk] = pv
            if eff_pid: merged_pi.pop(eff_pid, None); merged_pi[eff_pid] = {"rework_takeaway": rw, "error_takeaway": err, "mcp_takeaway": mcp}
            if len(merged_pi) > MAX_PROJECT_INSIGHTS: merged_pi = dict(list(merged_pi.items())[-MAX_PROJECT_INSIGHTS:])
            scoped_ss = dict(cur.get("scoped_summaries") or {})
            skey = f"{eff_pid}|{eff_period}"
            scoped_ss.pop(skey, None); scoped_ss[skey] = {"rework_takeaway": rw, "error_takeaway": err, "mcp_takeaway": mcp, "change_highlight": parsed["change_highlight"], "evaluated_at": now_iso}
            if len(scoped_ss) > 12: scoped_ss = dict(list(scoped_ss.items())[-12:])
            upd = {"last_evaluated_at": now_iso, "evaluated_at": now_iso, "last_checked_at": now_iso, "last_status": "ok", "sessions_reviewed": int(ev["sessions_reviewed"]), "cost_micros": int(settled_micros), "cost_usd": round(int(settled_micros) / 1_000_000.0, 6), "project_insights": merged_pi, "scoped_summaries": scoped_ss, "trigger_source": eff_trigger, "last_scope_project_id": eff_pid, "last_scope_period": eff_period, "idle_note": "", "last_fingerprint": ev["fingerprint"], "last_sessions_reviewed": int(ev["sessions_reviewed"]), "last_error_events_count": int(ev["error_events_count"]), "last_latest_session_ts": float(ev["latest_session_ts"]), "last_latest_error_ts": float(ev["latest_error_ts"])}
            if not eff_pid: upd.update({"rework_takeaway": rw, "error_takeaway": err, "mcp_takeaway": mcp, "change_highlight": parsed["change_highlight"], "rework_verdict": rw, "top_error_pattern": err, "idle_mcp_summary": mcp})
            cur.update(upd)
            summary = _state_to_summary(cur)
        _invalidate_web_stats_cache()
        is_manual = eff_trigger == "manual" or force
        with contextlib.suppress(Exception):
            relay_bus.publish_event("telemetry_refresh", title="Analytics & KPI Insights Updated", body=parsed["change_highlight"] or rw or "Digest insights refreshed.", severity="info", url="/web#analytics", data={"model_key": DIGEST_MODEL_KEY, "model_label": DIGEST_MODEL_LABEL, "sessions_reviewed": int(ev["sessions_reviewed"]), "project_id": eff_pid, "period": eff_period, "trigger_source": eff_trigger}, dedupe_key="" if is_manual else "telemetry_refresh:scheduled", cooldown_s=0 if is_manual else 300, bg_dir=eff_bg)
        return {**_attach_evidence_to_summary(summary, ev, project_id=project_id, period=period), "status": "ok", "skipped": False}

def maybe_trigger_due_digest_async(bundle: dict[str, Any] | None = None, *, bg_dir: Path | None = None, force_in_test: bool = False) -> bool:
    """Perform an O(1) due check and spawn at most one background daemon thread when due."""
    if os.getenv("PYTEST_CURRENT_TEST") and not force_in_test: return False
    eff_bg = _resolve_bg_dir(bg_dir)
    state = _read_state_unlocked(eff_bg / DIGEST_STATE_FILENAME)
    if (cadence := int(state["cadence_hours"])) <= 0: return False
    ref_ep = _parse_utc_epoch(state.get("last_checked_at")) or _parse_utc_epoch(state.get("last_evaluated_at"))
    if ref_ep is not None and (time.time() - ref_ep) < (cadence * 3600): return False
    key = _bg_lock_key(eff_bg)
    with _ASYNC_LOCK:
        if key in _ASYNC_INFLIGHT: return False
        _ASYNC_INFLIGHT.add(key)
    def _runner() -> None:
        try: evaluate_digest_once(bundle=bundle, force=False, trigger_source="scheduled", bg_dir=eff_bg)
        except Exception: pass
        finally:
            with _ASYNC_LOCK: _ASYNC_INFLIGHT.discard(key)
    try: threading.Thread(target=_runner, name="agy-api-digest-eval", daemon=True).start()
    except BaseException:
        with _ASYNC_LOCK: _ASYNC_INFLIGHT.discard(key)
        raise
    return True

def _scheduler_loop(poll_interval_s: float, stop_event: threading.Event) -> None:
    if stop_event.wait(timeout=min(15.0, poll_interval_s)): return
    while not stop_event.is_set():
        with contextlib.suppress(Exception): evaluate_digest_once(force=False, trigger_source="scheduled")
        if stop_event.wait(timeout=poll_interval_s): break

def start_digest_scheduler(*, poll_interval_s: float = 300.0, force_in_test: bool = False) -> bool:
    """Start the background digest scheduler daemon thread (skipped under pytest)."""
    global _SCHED_THREAD, _SCHED_STOP_EVENT
    if os.getenv("PYTEST_CURRENT_TEST") and not force_in_test: return False
    with _SCHED_LOCK:
        if _SCHED_THREAD is not None and _SCHED_THREAD.is_alive(): return False
        stop_event = threading.Event()
        th = threading.Thread(target=_scheduler_loop, args=(max(1.0, float(poll_interval_s)), stop_event), name="agy-api-digest-scheduler", daemon=True)
        try: th.start()
        except BaseException: stop_event.set(); raise
        _SCHED_STOP_EVENT, _SCHED_THREAD = stop_event, th
        return True

def stop_digest_scheduler(*, timeout_s: float = 2.0) -> None:
    """Signal the background digest scheduler thread to stop and wait briefly."""
    global _SCHED_THREAD, _SCHED_STOP_EVENT
    with _SCHED_LOCK:
        th, ev = _SCHED_THREAD, _SCHED_STOP_EVENT
        _SCHED_THREAD, _SCHED_STOP_EVENT = None, None
        if ev is not None: ev.set()
    if th is not None and th.is_alive(): th.join(timeout=timeout_s)

def _apply_digest_post_sync(data: dict[str, Any]) -> dict[str, Any]:
    has_cadence, action = ("cadence_hours" in data), str(data.get("action") or "").strip().lower()
    if action and action != "run_now": raise ValueError(f"Unsupported digest action: {action!r}")
    if not has_cadence and action != "run_now": raise ValueError('Expected {"cadence_hours": N} and/or {"action": "run_now"}.')
    pid, period = str(data.get("project_id") or "").strip()[:120], str(data.get("period") or "").strip()[:40]
    summary = set_digest_cadence(data["cadence_hours"], project_id=pid, period=period) if has_cadence else {}
    return evaluate_digest_once(force=True, trigger_source="manual", project_id=pid, period=period) if action == "run_now" else summary

async def handle_digest_api_request(headers: list[tuple[bytes, bytes]], method: str, receive: Any, send: Any, scope: dict[str, Any] | None = None, *, raw_qs: str = "") -> bool:
    """Serve GET/HEAD/POST /web/api/digest using budget_web_api Deadbolt auth + CSRF guards."""
    if await reject_unapproved_password_header(send, headers, scope, method=method): return True
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)
    if auth is None:
        await _respond(send, 200 if method != "POST" else 401, {"ok": method != "POST", "locked": True}, method)
        return True
    if method == "POST":
        if await reject_if_cookie_csrf(send, auth, method, headers, scope): return True
        raw, too_big = await _read_body(receive)
        try:
            if too_big: raise ValueError("Request body too large.")
            if not isinstance(data := json.loads(raw.decode("utf-8") or "{}"), dict): raise ValueError("Expected JSON object.")
            summary = await anyio.to_thread.run_sync(_apply_digest_post_sync, data)
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            await _respond(send, 400, {"ok": False, "status": "BAD_REQUEST", "error": str(exc)[:200]}, method)
            return True
        await _respond(send, 200, {"ok": True, "locked": False, **summary}, method)
        return True
    qs = raw_qs or (scope["query_string"].decode("latin-1", errors="ignore") if isinstance(scope, dict) and isinstance(scope.get("query_string"), (bytes, bytearray)) else str((scope or {}).get("query_string") or ""))
    params = urllib.parse.parse_qs(qs, keep_blank_values=False)
    pid, period = str((params.get("project_id") or [""])[0] or "").strip()[:120], str((params.get("period") or [""])[0] or "").strip()[:40]
    summary = await anyio.to_thread.run_sync(lambda: get_digest_summary(project_id=pid, period=period))
    await _respond(send, 200, {"ok": True, "locked": False, **summary}, method)
    return True
