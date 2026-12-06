#!/usr/bin/env python3
"""agy_nexus.api_digest — Scheduled 2h–24h Gemini 4 Hydrogen API Digest & Zero-Cost Idle Gate.

Evaluates rework counters, genuine error patterns, and 0-call enabled MCPs on a user-set cadence
(0=Off, 2/4/6/8/12/16/24h). Skips external LLM calls ($0.00) when Off, not due, or idle.
"""
from __future__ import annotations

import contextlib, errno, fcntl, hashlib, json, os, re, sys, tempfile, threading, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import anyio

from agy_nexus import cloud_http, gemini_budget, gemini_key
from agy_nexus.budget_web_api import _read_body, _respond
import agy_nexus.config as cfg
from agy_nexus.hygiene import scrub_nxl_tokens
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header
from agy_nexus.wire_schemas import get_cached_schema_inventory, resolve_schema_data_dir

ALLOWED_CADENCES: tuple[int, ...] = (0, 2, 4, 6, 8, 12, 16, 24)
DEFAULT_CADENCE_HOURS = 12
DIGEST_MODEL_KEY = "hydrogen"
DIGEST_MODEL_ID = "gemini-4-hydrogen"
DIGEST_MODEL_LABEL = "Hydrogen 4"
DIGEST_STATE_FILENAME = "api_digest_state.json"
DIGEST_LOCK_FILENAME = ".api_digest_state.json.lock"
DIGEST_EVAL_LOCK_FILENAME = ".api_digest_eval.lock"

_ORIG_CFG_BG_DIR, _ORIG_CFG_DATA_DIR, _ORIG_HOME = cfg.AGY_BG_DIR, cfg.AGY_DATA_DIR, Path.home()
_EVAL_LOCKS_GUARD, _EVAL_LOCKS = threading.Lock(), {}
_ASYNC_LOCK, _ASYNC_INFLIGHT = threading.Lock(), set()
_SCHED_LOCK = threading.Lock()
_SCHED_THREAD: threading.Thread | None = None
_SCHED_STOP_EVENT: threading.Event | None = None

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
    return {
        "version": 1, "cadence_hours": DEFAULT_CADENCE_HOURS, "last_evaluated_at": None, "evaluated_at": None,
        "last_checked_at": None, "last_status": "never", "sessions_reviewed": 0, "cost_usd": 0.0, "cost_micros": 0,
        "rework_verdict": "", "top_error_pattern": None, "idle_mcp_summary": "", "idle_note": "",
        "last_fingerprint": "", "last_sessions_reviewed": 0, "last_error_events_count": 0,
        "last_latest_session_ts": 0.0, "last_latest_error_ts": 0.0,
    }

def _normalize_state(raw: Any) -> dict[str, Any]:
    state = _default_state()
    if not isinstance(raw, dict): return state
    if not isinstance(cad := raw.get("cadence_hours"), bool) and isinstance(cad, int) and cad in ALLOWED_CADENCES:
        state["cadence_hours"] = cad
    for k in ("last_evaluated_at", "evaluated_at", "last_checked_at"):
        if isinstance(raw.get(k), str) and raw[k].strip(): state[k] = raw[k].strip()
    state["evaluated_at"] = state["last_evaluated_at"] = state["last_evaluated_at"] or state["evaluated_at"]
    if isinstance(raw.get("last_status"), str) and raw["last_status"].strip(): state["last_status"] = raw["last_status"].strip()[:40]
    for int_k in ("sessions_reviewed", "cost_micros", "last_sessions_reviewed", "last_error_events_count"):
        if not isinstance(v := raw.get(int_k), bool) and isinstance(v, (int, float)): state[int_k] = max(0, int(v))
    for flt_k in ("cost_usd", "last_latest_session_ts", "last_latest_error_ts"):
        if not isinstance(v := raw.get(flt_k), bool) and isinstance(v, (int, float)): state[flt_k] = max(0.0, float(v))
    for str_k, lim in (("rework_verdict", 200), ("idle_mcp_summary", 160), ("idle_note", 200), ("last_fingerprint", 64)):
        if isinstance(raw.get(str_k), str): state[str_k] = scrub_nxl_tokens(raw[str_k]).strip()[:lim]
    tep = raw.get("top_error_pattern")
    state["top_error_pattern"] = scrub_nxl_tokens(tep).strip()[:160] if isinstance(tep, str) and tep.strip() else None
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
            os.chmod(tmp_path, 0o600)
            json.dump(data, fh, separators=(",", ":"))
            fh.flush(); os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600); os.replace(tmp_path, path); tmp_path = ""
    finally:
        if tmp_path:
            with contextlib.suppress(OSError): os.unlink(tmp_path)

@contextlib.contextmanager
def _locked_state(bg_dir: Path) -> Iterator[tuple[dict[str, Any], Path]]:
    bg_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path, lock_path = bg_dir / DIGEST_STATE_FILENAME, bg_dir / DIGEST_LOCK_FILENAME
    if state_path.is_symlink() or lock_path.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to access symlinked digest store file: {state_path.name}")
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lock_fh:
        with contextlib.suppress(OSError): os.chmod(lock_path, 0o600)
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if state_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing to access symlinked digest store file: {state_path.name}")
            state = _read_state_unlocked(state_path)
            yield state, state_path
            _write_atomic_600(state_path, state)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

def _state_to_summary(state: dict[str, Any]) -> dict[str, Any]:
    cadence = int(state["cadence_hours"])
    last_eval, last_status = (state.get("last_evaluated_at") or state.get("evaluated_at") or None), str(state.get("last_status") or "never")
    return {
        "cadence_hours": cadence, "allowed_cadences": list(ALLOWED_CADENCES), "cadence_label": _cadence_label(cadence),
        "last_evaluated_at": last_eval, "evaluated_at": last_eval, "last_checked_at": state.get("last_checked_at") or None,
        "last_status": last_status, "sessions_reviewed": int(state.get("sessions_reviewed") or 0),
        "cost_usd": round(float(state.get("cost_usd") or 0.0), 6), "model_key": DIGEST_MODEL_KEY, "model_label": DIGEST_MODEL_LABEL,
        "rework_verdict": scrub_nxl_tokens(str(state.get("rework_verdict") or ""))[:200], "top_error_pattern": state.get("top_error_pattern"),
        "idle_mcp_summary": scrub_nxl_tokens(str(state.get("idle_mcp_summary") or ""))[:160],
        "skipped_idle": last_status == "skipped_idle", "idle_note": scrub_nxl_tokens(str(state.get("idle_note") or ""))[:200],
        "api_key_configured": gemini_key.is_gemini_key_configured(),
    }

def get_digest_summary(*, bg_dir: Path | None = None) -> dict[str, Any]:
    """Return fast O(1) sanitized Gemini API Digest status safe for /web/api/stats, boot, and /web/api/digest."""
    return _state_to_summary(_read_state_unlocked(_resolve_bg_dir(bg_dir) / DIGEST_STATE_FILENAME))

def set_digest_cadence(cadence_hours: int, *, bg_dir: Path | None = None) -> dict[str, Any]:
    """Validate and atomically persist digest cadence (0, 2, 4, 6, 8, 12, 16, 24) and return updated summary."""
    if isinstance(cadence_hours, bool) or not isinstance(cadence_hours, int) or cadence_hours not in ALLOWED_CADENCES:
        raise ValueError(f"cadence_hours must be one of {ALLOWED_CADENCES}.")
    eff_bg = _resolve_bg_dir(bg_dir)
    with _locked_state(eff_bg) as (state, _p):
        state["cadence_hours"] = cadence_hours
    _invalidate_web_stats_cache()
    return get_digest_summary(bg_dir=eff_bg)

def _read_json_safe(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file(): return {}
    try: return obj if isinstance(obj := json.loads(path.read_text(encoding="utf-8", errors="replace")), dict) else {}
    except (OSError, ValueError): return {}

def _read_jsonl_tail(path: Path, limit: int = 500) -> list[dict[str, Any]]:
    if path.is_symlink() or not path.is_file(): return []
    try: lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    except OSError: return []
    out: list[dict[str, Any]] = []
    for ln in lines:
        if ln.strip().startswith("{"):
            with contextlib.suppress(ValueError):
                if isinstance(obj := json.loads(ln), dict): out.append(obj)
    return out

def _collect_rework_evidence(bundle: dict[str, Any] | None, eff_bg: Path) -> tuple[int, float, dict[str, Any]]:
    cache = _read_json_safe(eff_bg / "nexus_stats_cache.json")
    convs = cache.get("conversations") if isinstance(cache.get("conversations"), dict) else {}
    latest_ts = max((float(c.get("mtime") or 0.0) for c in convs.values() if isinstance(c, dict)), default=0.0)
    if isinstance(bundle, dict):
        kpis, rw = (bundle.get("kpis") or bundle.get("summary") or {}), (bundle.get("rework_summary") if isinstance(bundle.get("rework_summary"), dict) else {})
        snap = {
            "edit_ops": int(rw.get("edit_ops") or 0), "unique_files_edited": int(rw.get("unique_files_edited") or 0),
            "rework_loops": int(rw.get("rework_loops") or 0), "failed_tool_steps": int(rw.get("failed_tool_steps") or 0),
            "sessions_with_edits": int(rw.get("sessions_with_edits") or 0), "rework_rate_pct": round(float(rw.get("rework_rate_pct") or 0.0), 1),
            "first_pass_clean_pct": rw.get("first_pass_clean_pct"), "edits_per_file": rw.get("edits_per_file_per_session") or rw.get("edits_per_file"),
            "tool_success_pct": rw.get("tool_success_pct"), "total_steps": int(kpis.get("window_steps") or 0),
        }
        return max(int(kpis.get("total_conversations") or 0), len(convs)), round(latest_ts, 3), snap
    edit_ops = loops = failed = gross = surv = steps = sess_edits = 0
    for c in (c for c in convs.values() if isinstance(c, dict)):
        rw = c.get("rework_counters") if isinstance(c.get("rework_counters"), dict) else {}
        eo = int(rw.get("edit_ops") or 0)
        edit_ops, loops, failed = edit_ops + eo, loops + int(rw.get("rework_loops") or 0), failed + int(rw.get("failed_tool_steps") or 0)
        gross, surv = gross + int(rw.get("gross_edited_lines") or 0), surv + int(c.get("surviving_edited_lines") or 0)
        steps += sum(int(v or 0) for v in (c.get("day_steps") or {}).values()) if isinstance(c.get("day_steps"), dict) else 0
        sess_edits += int(eo > 0)
    rw_rate = round((loops / edit_ops) * 100.0, 1) if edit_ops > 0 else 0.0
    snap = {"edit_ops": edit_ops, "rework_loops": loops, "failed_tool_steps": failed, "gross_edited_lines": gross, "surviving_edited_lines": surv, "sessions_with_edits": sess_edits, "rework_rate_pct": rw_rate, "first_pass_clean_pct": round(max(0.0, 100.0 - rw_rate), 1) if edit_ops > 0 else None, "total_steps": steps}
    return len(convs), round(latest_ts, 3), snap

def _collect_error_evidence(bundle: dict[str, Any] | None, eff_bg: Path) -> tuple[int, float, list[dict[str, Any]]]:
    events = _read_jsonl_tail(eff_bg / "error_events.jsonl", limit=500)
    scan_cache = _read_json_safe(eff_bg / "error_scan_cache.json")
    for rec in (scan_cache.get("conversations") or {}).values() if isinstance(scan_cache.get("conversations"), dict) else ():
        if isinstance(rec, dict) and isinstance(rec.get("events"), list): events.extend(ev for ev in rec["events"] if isinstance(ev, dict))
    latest_ts, cat_counts, cat_samples, genuine_cnt = 0.0, {}, {}, 0
    for ev in events:
        if (cat := str(ev.get("category") or "unknown").strip()) == "canceled_interrupted": continue
        genuine_cnt += 1
        if not isinstance(ev.get("ts"), bool) and isinstance(ev.get("ts"), (int, float)): latest_ts = max(latest_ts, float(ev["ts"]))
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        if (det := scrub_nxl_tokens(str(ev.get("detail") or "").strip())[:120]) and cat not in cat_samples: cat_samples[cat] = det
    if isinstance(bundle, dict) and isinstance(bundle.get("error_summary"), dict):
        es = bundle["error_summary"]
        genuine_cnt = max(genuine_cnt, int(es.get("total_genuine_errors") or es.get("total_errors") or 0))
        for row in es.get("by_category") or ():
            if isinstance(row, dict) and (c_key := str(row.get("key") or "")) and (cnt := int(row.get("count") or 0)) > 0:
                cat_counts[c_key] = max(cat_counts.get(c_key, 0), cnt)
    top = [{"category": k, "count": v, "sample": cat_samples.get(k, "")} for k, v in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
    return genuine_cnt, round(latest_ts, 3), top

def _match_called_servers(records: list[dict[str, Any]], enabled_mcps: list[str]) -> set[str]:
    called, norm_map = set(), {s.lower().replace("-", "_"): s for s in enabled_mcps}
    for rec in records:
        rpc, tool = str(rec.get("rpc") or "").strip().lower(), str(rec.get("tool") or "").strip()
        if (rpc and rpc not in ("tools/call", "-")) or tool == "-" or tool.startswith("[rpc:"): continue
        if (srv := str(rec.get("server") or "").strip()) and srv in enabled_mcps: called.add(srv); continue
        tool_low, prod_low, door_low = tool.lower(), str(rec.get("product") or "").lower(), str(rec.get("doorway") or "").lower()
        if door_low == "praxis" or "praxis" in prod_low or tool_low.startswith(("praxis_", "polyglot_")): called.add("agy-praxis-mcp"); continue
        matched = False
        for norm, orig in norm_map.items():
            if tool_low.startswith((f"mcp_{norm}_", f"{norm}_", f"{orig.lower()}_")): called.add(orig); matched = True
        if not matched and (door_low == "nexus" or "nexus" in prod_low or (tool_low and not tool_low.startswith("mcp_"))): called.add("agy-nexus-mcp")
    return called

def _collect_idle_mcps(bundle: dict[str, Any] | None, eff_data: Path, eff_bg: Path) -> list[str]:
    wt = (bundle.get("wire_telemetry") if isinstance(bundle, dict) else None) or {}
    mcp_rows = wt.get("mcp_servers") if isinstance(wt.get("mcp_servers"), list) else None
    if mcp_rows is None:
        try: mcp_rows = get_cached_schema_inventory(data_dir=eff_data, include_live_local=False, bg_dir=eff_bg).get("mcp_servers") or []
        except Exception: mcp_rows = []
    enabled = sorted({str(r.get("server") or "").strip() for r in mcp_rows if isinstance(r, dict) and r.get("enabled", True) and str(r.get("server") or "").strip()})
    if not enabled: return []
    records = _read_jsonl_tail(eff_bg / "mcp_telemetry_ledger.jsonl", limit=400)
    if isinstance(wt.get("recent_calls"), list): records.extend(r for r in wt["recent_calls"] if isinstance(r, dict))
    called = _match_called_servers(records, enabled)
    return [srv for srv in enabled if srv not in called]

def collect_digest_evidence(bundle: dict[str, Any] | None = None, *, data_dir: Path | None = None, bg_dir: Path | None = None) -> dict[str, Any]:
    """Collect deterministic rework, error, and 0-call enabled MCP counters with a stable fingerprint."""
    eff_bg = _resolve_bg_dir(bg_dir)
    sessions_reviewed, latest_session_ts, rework_snap = _collect_rework_evidence(bundle, eff_bg)
    error_events_count, latest_error_ts, top_errors = _collect_error_evidence(bundle, eff_bg)
    idle_mcps = _collect_idle_mcps(bundle, resolve_schema_data_dir(eff_bg, data_dir), eff_bg)
    fp_payload = {
        "sessions_reviewed": sessions_reviewed, "latest_session_ts": latest_session_ts,
        "error_events_count": error_events_count, "latest_error_ts": latest_error_ts,
        "rework_snapshot": rework_snap, "top_errors": top_errors, "idle_mcps": idle_mcps,
    }
    return {"fingerprint": hashlib.sha256(json.dumps(fp_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:32], **fp_payload}

def _is_idle_since_last(state: dict[str, Any], ev: dict[str, Any]) -> tuple[bool, str]:
    if ev["sessions_reviewed"] == 0 and ev["error_events_count"] == 0: return True, "No sessions or errors recorded yet ($0.00 spent)."
    if not state.get("last_evaluated_at"): return False, ""
    no_new = (
        ev["fingerprint"] == state.get("last_fingerprint")
        or (ev["sessions_reviewed"] <= int(state.get("last_sessions_reviewed") or 0) and ev["error_events_count"] <= int(state.get("last_error_events_count") or 0)
            and ev["latest_session_ts"] <= float(state.get("last_latest_session_ts") or 0.0) and ev["latest_error_ts"] <= float(state.get("last_latest_error_ts") or 0.0))
    )
    return (True, "Zero new sessions or errors since last digest ($0.00 spent).") if no_new else (False, "")

def _parse_digest_response(resp: dict[str, Any]) -> tuple[str, str | None, str, dict[str, int]]:
    cands = [c for c in (resp.get("candidates") or ()) if isinstance(c, dict)]
    parts = [p["text"] for c in cands if isinstance(c.get("content"), dict) for p in (c["content"].get("parts") or ()) if isinstance(p, dict) and isinstance(p.get("text"), str)]
    raw_txt = "\n".join(parts).strip()
    if raw_txt.startswith("```"): raw_txt = "\n".join(ln for ln in raw_txt.splitlines() if not ln.strip().startswith("```")).strip()
    if not raw_txt:
        fin = str(cands[0].get("finishReason") or "empty") if cands else "no_candidates"
        raise ValueError(f"Empty Gemini digest output (finishReason={fin}).")
    if not isinstance(parsed := json.loads(raw_txt), dict): raise ValueError("Gemini digest response must be a JSON object.")
    verdict = scrub_nxl_tokens(str(parsed.get("rework_verdict") or "")).strip()[:200]
    raw_top = parsed.get("top_error_pattern")
    top_err = None if raw_top is None or str(raw_top).strip().lower() in ("", "none", "null") else scrub_nxl_tokens(str(raw_top).strip())[:160]
    idle_sum = scrub_nxl_tokens(str(parsed.get("idle_mcp_summary") or "")).strip()[:160]
    um = resp.get("usageMetadata") if isinstance(resp.get("usageMetadata"), dict) else {}
    usage = {"prompt_tokens": max(0, int(um.get("promptTokenCount") or 0)), "cached_tokens": max(0, int(um.get("cachedContentTokenCount") or 0)), "output_tokens": max(0, int(um.get("candidatesTokenCount") or 0)), "thinking_tokens": max(0, int(um.get("thoughtsTokenCount") or 0))}
    return verdict, top_err, idle_sum, usage

def _redact_secret_error(raw_msg: str, api_key: str = "") -> str:
    msg = str(raw_msg or "")
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", msg)
    return re.sub(r"AIza[A-Za-z0-9_-]+", "[REDACTED]", msg)

def _persist_skip_status(eff_bg: Path, status: str, now_iso: str, note: str, api_key: str = "") -> dict[str, Any]:
    clean_note = scrub_nxl_tokens(_redact_secret_error(note, api_key))[:200]
    with _locked_state(eff_bg) as (state, _p):
        state["last_checked_at"], state["last_status"], state["idle_note"] = now_iso, status, clean_note
        summary = _state_to_summary(state)
    _invalidate_web_stats_cache()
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

def evaluate_digest_once(*, bundle: dict[str, Any] | None = None, force: bool = False, data_dir: Path | None = None, bg_dir: Path | None = None, quota_info: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one single-flight digest check/evaluation with idle zero-cost gate, budget hold, and token settlement."""
    eff_bg = _resolve_bg_dir(bg_dir)
    with _single_flight_eval(eff_bg):
        now_ep, state = time.time(), _read_state_unlocked(eff_bg / DIGEST_STATE_FILENAME)
        now_iso, cadence = _iso_utc(now_ep), int(state["cadence_hours"])
        if not force:
            if cadence <= 0: return {**_state_to_summary(state), "status": "off", "skipped": True}
            ref_ep = _parse_utc_epoch(state.get("last_checked_at")) or _parse_utc_epoch(state.get("last_evaluated_at"))
            if ref_ep is not None and (now_ep - ref_ep) < (cadence * 3600): return {**_state_to_summary(state), "status": "not_due", "skipped": True}
        ev = collect_digest_evidence(bundle, data_dir=data_dir, bg_dir=eff_bg)
        if not force:
            is_idle, note = _is_idle_since_last(state, ev)
            if is_idle: return _persist_skip_status(eff_bg, "skipped_idle", now_iso, note)
        api_key, _from_env = gemini_key.resolve_gemini_api_key()
        if not api_key: return _persist_skip_status(eff_bg, "skipped_no_key", now_iso, "GEMINI_API_KEY not configured ($0.00 spent).")

        hold_id, settled = "", False
        try:
            gate = gemini_budget.acquire_start_gate(quota_info=quota_info, bg_dir=eff_bg)
            if not gate.get("ok"):
                return _persist_skip_status(eff_bg, "skipped_budget", now_iso, f"Skipped by budget governor ({gate.get('status', 'BUDGET_LOW')}; $0.00 spent).")
            hold_id = str(gate["hold_id"])
            snap = {"sessions_reviewed": ev["sessions_reviewed"], "error_events_count": ev["error_events_count"], "rework_snapshot": ev["rework_snapshot"], "top_errors": ev["top_errors"], "idle_mcps": ev["idle_mcps"][:12]}
            prompt = ('Analyze this local AI IDE telemetry snapshot and return ONLY valid JSON with keys:\n{"rework_verdict": "<=200 chars distinguishing planned iteration vs retry loops", "top_error_pattern": "<=160 chars or null if no errors", "idle_mcp_summary": "<=160 chars summarizing 0-call enabled MCPs"}\nSnapshot: ' + json.dumps(snap, separators=(",", ":")))
            payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048, "responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": "LOW"}}}
            verdict, top_err, idle_sum, usage = _parse_digest_response(cloud_http.post_gemini_generate(DIGEST_MODEL_ID, payload))
            settled_micros = gemini_budget.settle_spend(hold_id, model_key=DIGEST_MODEL_KEY, usage=usage, kind="api_digest", bg_dir=eff_bg)
            settled = True
            if settled_micros is None:
                from agy_nexus.model_pricing import compute_step_cost_micros
                p_tok, c_tok = usage["prompt_tokens"], min(usage["prompt_tokens"], usage["cached_tokens"])
                settled_micros = compute_step_cost_micros(DIGEST_MODEL_KEY, time.strftime("%Y-%m-%d"), p_tok - c_tok, c_tok, usage["output_tokens"] + usage["thinking_tokens"], bg_dir=eff_bg)
        except Exception as exc:
            return _persist_skip_status(eff_bg, "error", now_iso, _redact_secret_error(f"Digest evaluation failed: {exc}", api_key), api_key=api_key)
        finally:
            if hold_id and not settled:
                with contextlib.suppress(Exception): gemini_budget.release_hold(hold_id, bg_dir=eff_bg)

        with _locked_state(eff_bg) as (cur, _p):
            cur.update({
                "last_evaluated_at": now_iso, "evaluated_at": now_iso, "last_checked_at": now_iso, "last_status": "ok",
                "sessions_reviewed": int(ev["sessions_reviewed"]), "cost_micros": int(settled_micros),
                "cost_usd": round(int(settled_micros) / 1_000_000.0, 6), "rework_verdict": verdict,
                "top_error_pattern": top_err, "idle_mcp_summary": idle_sum, "idle_note": "",
                "last_fingerprint": ev["fingerprint"], "last_sessions_reviewed": int(ev["sessions_reviewed"]),
                "last_error_events_count": int(ev["error_events_count"]), "last_latest_session_ts": float(ev["latest_session_ts"]),
                "last_latest_error_ts": float(ev["latest_error_ts"]),
            })
            summary = _state_to_summary(cur)
        _invalidate_web_stats_cache()
        return {**summary, "status": "ok", "skipped": False}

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
        try: evaluate_digest_once(bundle=bundle, force=False, bg_dir=eff_bg)
        except Exception: pass
        finally:
            with _ASYNC_LOCK: _ASYNC_INFLIGHT.discard(key)
    try:
        threading.Thread(target=_runner, name="agy-api-digest-eval", daemon=True).start()
    except BaseException:
        with _ASYNC_LOCK: _ASYNC_INFLIGHT.discard(key)
        raise
    return True

def _scheduler_loop(poll_interval_s: float, stop_event: threading.Event) -> None:
    if stop_event.wait(timeout=min(15.0, poll_interval_s)): return
    while not stop_event.is_set():
        with contextlib.suppress(Exception): evaluate_digest_once(force=False)
        if stop_event.wait(timeout=poll_interval_s): break

def start_digest_scheduler(*, poll_interval_s: float = 300.0, force_in_test: bool = False) -> bool:
    """Start the background digest scheduler daemon thread (skipped under pytest)."""
    global _SCHED_THREAD, _SCHED_STOP_EVENT
    if os.getenv("PYTEST_CURRENT_TEST") and not force_in_test: return False
    with _SCHED_LOCK:
        if _SCHED_THREAD is not None and _SCHED_THREAD.is_alive(): return False
        stop_event = threading.Event()
        th = threading.Thread(target=_scheduler_loop, args=(max(1.0, float(poll_interval_s)), stop_event), name="agy-api-digest-scheduler", daemon=True)
        try:
            th.start()
        except BaseException:
            stop_event.set()
            raise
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
    summary: dict[str, Any] = set_digest_cadence(data["cadence_hours"]) if has_cadence else {}
    return evaluate_digest_once(force=True) if action == "run_now" else summary

async def handle_digest_api_request(headers: list[tuple[bytes, bytes]], method: str, receive: Any, send: Any, scope: dict[str, Any] | None = None) -> bool:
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
    summary = await anyio.to_thread.run_sync(get_digest_summary)
    await _respond(send, 200, {"ok": True, "locked": False, **summary}, method)
    return True
