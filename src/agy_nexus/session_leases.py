#!/usr/bin/env python3
"""agy_nexus.session_leases — Atomic 0600 1:1:1 Scoped `nxl_` Session Lease Store."""
from __future__ import annotations

from contextlib import closing, contextmanager, suppress
from datetime import datetime, timezone
import errno, hashlib, hmac, json, os, re, secrets, shutil, sqlite3, tempfile, time
from pathlib import Path
from typing import Any, Iterator

import agy_nexus.config as cfg
from agy_nexus.dual_leases import (
    bind_discovery_lease_in_place, build_lease_record, check_lease_record_usable,
    is_discovery_lease, mutate_lease_record, resolve_standing_fallback, sanitize_lease_summary,
)
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.handoff_queue_store import _parse_workspace_uris, _read_index_unlocked, _strip_ws_uri, canonicalize_handoff_id
from agy_nexus.hygiene import scrub_nxl_text
from agy_nexus.reply_guidance import build_error_guidance

DEFAULT_LEASE_MAX_SECONDS = 14400
DEFAULT_LEASE_REVISIT_SECONDS = 3600
DEFAULT_APPROVAL_WINDOW_SECONDS = 1800
ALLOWED_LEASE_HOURS: tuple[int, ...] = (1, 2, 4, 8, 12)
ALLOWED_REVISIT_SECONDS: tuple[int, ...] = (900, 1800, 3600, 7200, 14400)  # 15m, 30m, 1h, 2h, 4h
ALLOWED_APPROVAL_WINDOW_SECONDS: tuple[int, ...] = (900, 1800, 3600)  # 15m, 30m, 1h
ALLOWED_LEASE_SCOPES: tuple[str, ...] = ("read_only", "read_write", "read_handoff")
LEASES_FILENAME, LEASES_LOCK_FILENAME, MAX_CLOSED_LEASES = "session_leases.json", "session_leases.lock", 200

class LeaseStoreError(RuntimeError):
    """Raised when session lease store files violate symlink or safety invariants."""
    status, code = 500, "STORE_SYMLINK_REJECTED"

def is_lease_token(token: str) -> bool:
    """Return True iff `token` is a string starting with the `nxl_` lease prefix."""
    return isinstance(token, str) and token.strip().startswith("nxl_")

def lease_error_json(code: str, message: str, *, assistant_guidance: str = "") -> str:
    """Return compact JSON error payload for scoped session lease denial."""
    extra = scrub_nxl_text(assistant_guidance.strip()) if isinstance(assistant_guidance, str) and assistant_guidance.strip() else ""
    guidance = scrub_nxl_text(build_error_guidance(extra or "Explain the lock or scope state clearly."))
    return json.dumps({"ok": False, "locked": True, "status": str(code or "LEASE_DENIED"), "error": scrub_nxl_text(str(message or "")), "assistant_guidance": guidance}, separators=(",", ":"), ensure_ascii=False)

def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    """Resolve background state directory dynamically from `cfg.AGY_BG_DIR` when omitted."""
    return Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR).expanduser()

def _ensure_bg_dir(bg_path: Path) -> Path:
    """Ensure `bg_path` exists with strict 0700 permissions (preserving symlinks untouched)."""
    bg_path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not bg_path.is_symlink():
        with suppress(OSError): os.chmod(bg_path, 0o700)
    return bg_path

def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via mkstemp, fchmod 0600, fsync, and os.replace."""
    if path.is_symlink(): raise LeaseStoreError(f"Refusing to write symlinked store file: {path.name}")
    _ensure_bg_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True; fh.write(text); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        with suppress(OSError): tmp_path.unlink()
        raise

def _normalize_defaults(raw: Any) -> dict[str, int]:
    """Normalize persisted global lease defaults to allowed duration/revisit values."""
    d = raw if isinstance(raw, dict) else {}
    mh, rs = d.get("max_duration_hours"), d.get("revisit_seconds")
    return {
        "max_duration_hours": int(mh) if not isinstance(mh, bool) and isinstance(mh, int) and mh in ALLOWED_LEASE_HOURS else 4,
        "revisit_seconds": int(rs) if not isinstance(rs, bool) and isinstance(rs, int) and rs in ALLOWED_REVISIT_SECONDS else DEFAULT_LEASE_REVISIT_SECONDS,
    }

def _normalize_approval_window(raw: Any) -> int:
    """Normalize persisted approval request window to an allowed TTL in seconds."""
    return int(raw) if not isinstance(raw, bool) and isinstance(raw, int) and raw in ALLOWED_APPROVAL_WINDOW_SECONDS else DEFAULT_APPROVAL_WINDOW_SECONDS

def _parse_allowed_int(val: Any, allowed: tuple[int, ...], name: str) -> int:
    """Validate an integer parameter against an explicit allowlist, rejecting booleans."""
    if isinstance(val, bool) or not (isinstance(val, int) or (isinstance(val, str) and val.lstrip("-").isdigit())):
        raise ValueError(f"{name} must be one of {allowed}.")
    if (num := int(val)) not in allowed: raise ValueError(f"{name} must be one of {allowed}, got {num!r}.")
    return num

def _load_leases_doc(leases_path: Path) -> dict[str, Any]:
    """Load session_leases.json safely without following symlinks."""
    doc: dict[str, Any] = {"version": 1, "defaults": _normalize_defaults(None), "approval_window_seconds": DEFAULT_APPROVAL_WINDOW_SECONDS, "leases": []}
    if not leases_path.is_file() or leases_path.is_symlink(): return doc
    try:
        loaded = json.loads(leases_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict) and isinstance(loaded.get("leases"), list):
            raw_aw = loaded.get("approval_window_seconds")
            if raw_aw is None and isinstance(loaded.get("defaults"), dict): raw_aw = loaded["defaults"].get("approval_window_seconds")
            return {"version": 1, "defaults": _normalize_defaults(loaded.get("defaults")), "approval_window_seconds": _normalize_approval_window(raw_aw), "leases": [dict(x) for x in loaded["leases"] if isinstance(x, dict)]}
    except Exception:
        with suppress(OSError):
            if leases_path.stat().st_size > 0:
                shutil.copy2(leases_path, leases_path.with_name(f"session_leases.corrupt.{int(datetime.now(timezone.utc).timestamp())}.json"))
    return doc

@contextmanager
def _locked_leases(bg_dir: Path | str | None = None, *, write: bool = True) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    """Lock `session_leases.lock` with flock, load `session_leases.json`, and persist on save."""
    bg_path = _resolve_bg_dir(bg_dir)
    leases_path, lock_path, state = bg_path / LEASES_FILENAME, bg_path / LEASES_LOCK_FILENAME, {"save": False}
    if leases_path.is_symlink() or lock_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {leases_path.name}")
    if not write and not leases_path.is_file():
        yield {"version": 1, "defaults": _normalize_defaults(None), "approval_window_seconds": DEFAULT_APPROVAL_WINDOW_SECONDS, "leases": []}, leases_path, state; return
    _ensure_bg_dir(bg_path)
    try: fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP: raise LeaseStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if leases_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {leases_path.name}")
            doc = _load_leases_doc(leases_path)
            yield doc, leases_path, state
            if write and state["save"]: _write_mode_600(leases_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally: flock(lf.fileno(), LOCK_UN)

def get_lease_defaults(bg_dir: Path | str | None = None) -> dict[str, int]:
    """Return persisted global lease defaults (`max_duration_hours`, `revisit_seconds`)."""
    with _locked_leases(bg_dir, write=False) as (doc, _, _): return _normalize_defaults(doc.get("defaults"))

def set_lease_defaults(bg_dir: Path | str | None = None, *, max_duration_hours: int | None = None, revisit_seconds: int | None = None) -> dict[str, int]:
    """Validate and persist global lease defaults (`0600` under `flock`)."""
    new_h = _parse_allowed_int(max_duration_hours, ALLOWED_LEASE_HOURS, "max_duration_hours") if max_duration_hours is not None else None
    new_r = _parse_allowed_int(revisit_seconds, ALLOWED_REVISIT_SECONDS, "revisit_seconds") if revisit_seconds is not None else None
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        cur = _normalize_defaults(doc.get("defaults"))
        cur["max_duration_hours"] = new_h if new_h is not None else cur["max_duration_hours"]
        cur["revisit_seconds"] = new_r if new_r is not None else cur["revisit_seconds"]
        doc["defaults"], state["save"] = cur, True
    return dict(cur)

def get_approval_window_seconds(bg_dir: Path | str | None = None) -> int:
    """Return persisted remote lease approval request window in seconds."""
    with _locked_leases(bg_dir, write=False) as (doc, _, _):
        raw = doc.get("approval_window_seconds")
        if raw is None and isinstance(doc.get("defaults"), dict): raw = doc["defaults"].get("approval_window_seconds")
        return _normalize_approval_window(raw)

def set_approval_window_seconds(bg_dir: Path | str | None = None, approval_window_seconds: int = DEFAULT_APPROVAL_WINDOW_SECONDS) -> int:
    """Validate and persist remote lease approval request window (`0600` under `flock`)."""
    val = _parse_allowed_int(approval_window_seconds, ALLOWED_APPROVAL_WINDOW_SECONDS, "approval_window_seconds")
    with _locked_leases(bg_dir, write=True) as (doc, _, state): doc["approval_window_seconds"], state["save"] = val, True
    return val

def _is_lease_active(rec: dict[str, Any], now_ts: float) -> bool:
    """Return True if a stored lease record is unrevoked and active (standing or within windows)."""
    if rec.get("revoked"): return False
    if bool(rec.get("standing")): return True
    return now_ts < float(rec.get("expires_at") or 0.0) and now_ts < float(rec.get("revisit_expires_at") or 0.0)

def _prune_leases(leases: list[dict[str, Any]], now_ts: float) -> list[dict[str, Any]]:
    """Keep all active leases and bound historical revoked/expired entries."""
    active = [rec for rec in leases if _is_lease_active(rec, now_ts)]
    closed = [rec for rec in leases if not _is_lease_active(rec, now_ts)]
    if len(closed) > MAX_CLOSED_LEASES:
        closed = sorted(closed, key=lambda r: float(r.get("last_seen_at") or r.get("created_at") or 0.0))[-MAX_CLOSED_LEASES:]
    return [*closed, *active]

def _sanitize_lease(rec: dict[str, Any], now_ts: float, *, fallback_from: dict[str, Any] | None = None, fallback_reason: str = "") -> dict[str, Any]:
    """Return non-secret lease summary (never exposes token_digest)."""
    return sanitize_lease_summary(rec, now_ts, fallback_from=fallback_from, fallback_reason=fallback_reason, default_revisit_s=DEFAULT_LEASE_REVISIT_SECONDS)

def issue_session_lease(
    bg_dir: Path | str | None = None, *, project_id: str = "", session_id: str = "", project_name: str = "",
    duration_hours: int | None = None, revisit_seconds: int | None = None, handoff_id: str = "",
    scope: str = "read_only", chat_label: str = "", standing: bool = False, match_code: str = "",
    discovery: bool = False, workspace_path: str = "", now: float | None = None,
) -> dict[str, Any]:
    """Mint an isolated 1-chat-to-1-lease `(token : project_id : session_id)` or standing/discovery record."""
    pid, sid, is_standing, is_disc = str(project_id or "").strip(), str(session_id or "").strip(), bool(standing), bool(discovery)
    if not is_disc and not pid: raise ValueError("project_id must be non-empty.")
    sc = "read_only" if is_disc else (scope.strip() if isinstance(scope, str) else "")
    if not is_disc and is_standing and sc != "read_only": raise ValueError("Standing leases only allow scope='read_only'.")
    if not is_standing and not is_disc and sc not in ALLOWED_LEASE_SCOPES: raise ValueError(f"scope must be one of {ALLOWED_LEASE_SCOPES}, got {scope!r}.")
    dur_h_arg = None if is_standing or duration_hours is None else _parse_allowed_int(duration_hours, ALLOWED_LEASE_HOURS, "duration_hours")
    rev_arg = None if is_standing or revisit_seconds is None else _parse_allowed_int(revisit_seconds, ALLOWED_REVISIT_SECONDS, "revisit_seconds")
    now_ts = float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        defaults = _normalize_defaults(doc.get("defaults"))
        dur_h = 0 if is_standing else (dur_h_arg if dur_h_arg is not None else defaults["max_duration_hours"])
        revisit_w = 0 if is_standing else (rev_arg if rev_arg is not None else defaults["revisit_seconds"])
        raw_token, record = build_lease_record(
            project_id=pid, session_id=sid, project_name=project_name, scope="read_only" if (is_standing or is_disc) else sc,
            chat_label=chat_label, handoff_id=handoff_id, standing=is_standing, dur_h=dur_h, revisit_w=revisit_w,
            now_ts=now_ts, match_code=match_code, discovery=is_disc, mounted=(False if is_disc else None), workspace_path=workspace_path,
        )
        doc["leases"], state["save"] = _prune_leases([*doc["leases"], record], now_ts), True
    return {"ok": True, "token": raw_token, "lease": _sanitize_lease(record, now_ts)}

def bind_discovery_lease(
    bg_dir: Path | str | None, raw_token: str, *, project_id: str, session_id: str = "", project_name: str = "", workspace_path: str = "", now: float | None = None,
) -> dict[str, Any]:
    """Atomically mount an unpinned discovery lease to `(project_id, session_id)` under flock."""
    tok = raw_token.strip() if isinstance(raw_token, str) else ""
    if not is_lease_token(tok): return {"ok": False, "code": "LEASE_TOKEN_INVALID", "error": "Invalid or missing nxl_ session lease token."}
    pid, sid = str(project_id or "").strip(), str(session_id or "").strip()
    if not pid: return {"ok": False, "code": "LEASE_INVALID_ARGS", "error": "project_id is required."}
    cand_digest, now_ts = hashlib.sha256(tok.encode("utf-8")).hexdigest(), float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        matched = next((rec for rec in reversed(doc["leases"]) if hmac.compare_digest(str(rec.get("token_digest") or ""), cand_digest)), None)
        if matched is None: return {"ok": False, "code": "LEASE_NOT_FOUND", "error": "Session lease token not recognized."}
        if (err := bind_discovery_lease_in_place(matched, project_id=pid, session_id=sid, project_name=project_name, workspace_path=workspace_path, now_ts=now_ts, default_revisit_s=DEFAULT_LEASE_REVISIT_SECONDS)):
            return err
        state["save"] = True
        return {"ok": True, "lease": _sanitize_lease(matched, now_ts)}

def update_session_lease(
    bg_dir: Path | str | None, lease_id: str, *, duration_hours: int | None = None,
    revisit_seconds: int | None = None, scope: str | None = None, standing: bool | None = None, now: float | None = None,
) -> dict[str, Any]:
    """Update an active lease's duration, revisit window, scope, or standing mode under flock."""
    lid = str(lease_id or "").strip()
    if not lid: return {"ok": False, "code": "LEASE_NOT_FOUND", "error": "lease_id is required."}
    dur_arg = None if duration_hours is None else _parse_allowed_int(duration_hours, ALLOWED_LEASE_HOURS, "duration_hours")
    rev_arg = None if revisit_seconds is None else _parse_allowed_int(revisit_seconds, ALLOWED_REVISIT_SECONDS, "revisit_seconds")
    sc_arg = (scope.strip() if isinstance(scope, str) else "") if scope is not None else None
    if sc_arg is not None and sc_arg not in ALLOWED_LEASE_SCOPES: raise ValueError(f"scope must be one of {ALLOWED_LEASE_SCOPES}, got {scope!r}.")
    if standing is not None and not isinstance(standing, bool): raise ValueError("standing must be a boolean.")
    now_ts = float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        rec = next((r for r in doc["leases"] if str(r.get("lease_id") or "") == lid), None)
        if rec is None: return {"ok": False, "code": "LEASE_NOT_FOUND", "lease_id": lid, "error": f"Lease '{lid}' not found."}
        if (err := mutate_lease_record(rec, now_ts, duration_hours=dur_arg, revisit_seconds=rev_arg, scope=sc_arg, standing=standing, defaults=_normalize_defaults(doc.get("defaults")), allowed_hours=ALLOWED_LEASE_HOURS, allowed_revisit_s=ALLOWED_REVISIT_SECONDS)): return err
        state["save"] = True
        return {"ok": True, "lease": _sanitize_lease(rec, now_ts)}

def _check_lease_usable(rec: dict[str, Any] | None, now_ts: float, required_scope: str = "") -> dict[str, Any] | None:
    """Return error dict if lease record is missing, revoked, expired, or lacks `required_scope`."""
    return check_lease_record_usable(rec, now_ts, required_scope)

def append_handoff_session_id(bg_dir: Path | str | None, lease_id: str, new_session_id: str, *, now: float | None = None) -> dict[str, Any]:
    """Append `new_session_id` to an active `read_handoff` lease without extending `expires_at`."""
    lid, new_sid = str(lease_id or "").strip(), str(new_session_id or "").strip()
    if not lid or not new_sid: return {"ok": False, "code": "LEASE_INVALID_ARGS", "error": "Both lease_id and new_session_id are required."}
    now_ts = float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        rec = next((r for r in doc["leases"] if str(r.get("lease_id") or "") == lid), None)
        if rec is None: return {"ok": False, "code": "LEASE_NOT_FOUND", "lease_id": lid, "error": f"Lease '{lid}' not found."}
        if (err := _check_lease_usable(rec, now_ts, "read_handoff")): return err
        if not str(rec.get("session_id") or "").strip():
            rec["session_id"], rec["short_session_id"], state["save"] = new_sid, new_sid[:8], True
        sids = rec.setdefault("session_ids", [str(rec.get("session_id") or "").strip()] if rec.get("session_id") else [])
        if new_sid not in sids: sids.append(new_sid); state["save"] = True
        return {"ok": True, "lease": _sanitize_lease(rec, now_ts)}

def validate_scoped_lease(
    bg_dir: Path | str | None, raw_token: str, *, target_project_id: str = "", target_session_id: str = "",
    require_session: bool = True, required_scope: str = "", now: float | None = None, touch: bool = True, allow_standing_fallback: bool = True,
) -> dict[str, Any]:
    """Validate `raw_token` against bound project, session_ids, and scope; optionally refresh revisit window."""
    tok = raw_token.strip() if isinstance(raw_token, str) else ""
    if not is_lease_token(tok): return {"ok": False, "code": "LEASE_TOKEN_INVALID", "error": "Invalid or missing nxl_ session lease token."}
    t_pid, t_sid = str(target_project_id or "").strip(), str(target_session_id or "").strip()
    if require_session and (not t_pid or not t_sid): return {"ok": False, "code": "LEASE_SCOPE_MISMATCH", "error": "Both target_project_id and target_session_id are required."}
    cand_digest, now_ts, req_sc = hashlib.sha256(tok.encode("utf-8")).hexdigest(), float(now) if now is not None else time.time(), str(required_scope or "").strip()
    with _locked_leases(bg_dir, write=touch) as (doc, _, state):
        matched = next((rec for rec in reversed(doc["leases"]) if hmac.compare_digest(str(rec.get("token_digest") or ""), cand_digest)), None)
        if (err := _check_lease_usable(matched, now_ts, req_sc)):
            fb_res, fb_saved = resolve_standing_fallback(doc["leases"], matched, err, now_ts, target_project_id=t_pid, required_scope=req_sc, touch=touch, allow_standing_fallback=allow_standing_fallback)
            if fb_res is not None:
                if fb_saved: state["save"] = True
                return fb_res
            return err
        assert matched is not None
        if is_discovery_lease(matched) and (require_session or t_pid):
            return {"ok": False, "code": "LEASE_NOT_MOUNTED", "error": "Unpinned discovery lease must be mounted to a project/session first."}
        is_standing, bound_pid, bound_sid = bool(matched.get("standing")), str(matched.get("project_id") or "").strip(), str(matched.get("session_id") or "").strip()
        bound_sids = {bound_sid, *(str(s).strip() for s in (matched.get("session_ids") or []) if str(s).strip())} - {""}
        if t_pid and t_pid != bound_pid: return {"ok": False, "code": "LEASE_SCOPE_MISMATCH", "error": f"Lease bound to project={bound_pid!r}, not project={t_pid!r}."}
        if require_session and not (is_standing and t_pid == bound_pid) and t_sid not in bound_sids: return {"ok": False, "code": "LEASE_SCOPE_MISMATCH", "error": f"Lease bound to project={bound_pid!r} session={bound_sid[:8]!r}, not project={t_pid!r} session={t_sid[:8]!r}."}
        if touch:
            matched["last_seen_at"], state["save"] = now_ts, True
            from .doorway_cidr_ledger import attach_lease_origin; attach_lease_origin(matched)
            if not is_standing: matched["revisit_expires_at"] = min(float(matched.get("expires_at") or 0.0), now_ts + int(matched.get("revisit_window_s") or DEFAULT_LEASE_REVISIT_SECONDS))
        return {"ok": True, "lease": _sanitize_lease(matched, now_ts)}

def validate_lease_token_only(
    bg_dir: Path | str | None, raw_token: str, *, required_scope: str = "", now: float | None = None, touch: bool = True, allow_standing_fallback: bool = True,
) -> dict[str, Any]:
    """Validate `raw_token` by digest/windows/scope without requiring a target session ID."""
    return validate_scoped_lease(bg_dir, raw_token, target_project_id="", target_session_id="", require_session=False, required_scope=required_scope, now=now, touch=touch, allow_standing_fallback=allow_standing_fallback)

def list_active_leases(bg_dir: Path | str | None = None, *, now: float | None = None) -> list[dict[str, Any]]:
    """Return active non-revoked, non-expired sanitized lease summaries."""
    now_ts = float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=False) as (doc, _, _): out = [_sanitize_lease(rec, now_ts) for rec in doc["leases"] if _is_lease_active(rec, now_ts)]
    out.sort(key=lambda item: float(item.get("last_seen_at") or item.get("created_at") or 0.0), reverse=True)
    return out

def _revoke_record(rec: dict[str, Any], now_ts: float, reason: str) -> dict[str, Any]:
    """Mark a lease record revoked, clear its in-memory waiter, and return sanitized response."""
    lid = str(rec.get("lease_id") or "")
    rec.update({"revoked": True, "revoked_at": now_ts, "revoked_reason": rec.get("revoked_reason") or reason})
    with suppress(Exception):
        from agy_nexus import lease_requests
        lease_requests.clear_waiters(lease_id=lid)
    return {"ok": True, "revoked": True, "lease_id": lid, "lease": _sanitize_lease(rec, now_ts)}

def revoke_lease(bg_dir: Path | str | None, lease_id: str, *, now: float | None = None) -> dict[str, Any]:
    """Revoke a single lease by `lease_id`."""
    lid, now_ts = str(lease_id or "").strip(), float(now) if now is not None else time.time()
    if not lid: return {"ok": False, "code": "LEASE_NOT_FOUND", "error": "lease_id is required."}
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        rec = next((r for r in doc["leases"] if str(r.get("lease_id") or "") == lid), None)
        if rec is None: return {"ok": False, "code": "LEASE_NOT_FOUND", "lease_id": lid, "error": f"Lease '{lid}' not found."}
        state["save"] = True; return _revoke_record(rec, now_ts, "revoked")

def revoke_lease_by_token(bg_dir: Path | str | None, raw_token: str, *, now: float | None = None) -> dict[str, Any]:
    """Revoke only the lease matching `raw_token`'s digest and clear its waiter."""
    tok = raw_token.strip() if isinstance(raw_token, str) else ""
    if not is_lease_token(tok): return {"ok": False, "code": "LEASE_TOKEN_INVALID", "error": "Invalid or missing nxl_ session lease token."}
    cand_digest, now_ts = hashlib.sha256(tok.encode("utf-8")).hexdigest(), float(now) if now is not None else time.time()
    with _locked_leases(bg_dir, write=True) as (doc, _, state):
        rec = next((r for r in reversed(doc["leases"]) if hmac.compare_digest(str(r.get("token_digest") or ""), cand_digest)), None)
        if rec is None: return {"ok": False, "code": "LEASE_NOT_FOUND", "error": "Session lease token not recognized."}
        state["save"] = True; return _revoke_record(rec, now_ts, "revoked_by_token")

def lock_all_leases(bg_dir: Path | str | None = None, *, now: float | None = None) -> dict[str, Any]:
    """Immediately revoke all unrevoked session leases in the store."""
    now_ts, revoked_count = float(now) if now is not None else time.time(), 0
    with _locked_leases(bg_dir, write=True) as (doc, leases_path, state):
        for rec in doc["leases"]:
            if not rec.get("revoked"): rec.update({"revoked": True, "revoked_at": now_ts, "revoked_reason": "lock_all"}); revoked_count += 1
        if revoked_count > 0 or leases_path.is_file(): state["save"] = True
    with suppress(Exception):
        from agy_nexus import lease_requests
        lease_requests.clear_waiters(clear_all=True)
    return {"ok": True, "revoked_count": revoked_count}

def _read_conv_from_tickets(bg_dir: Path, cid: str) -> tuple[str, str, list[str], str]:
    """Read-only lookup of (project_id, workspace, uris, title) from handoff ticket stores."""
    pid, ws, title, uris = "", "", "", []
    for cand in (bg_dir / "handoff_tickets.json", bg_dir / "staged_handoffs" / "index.json"):
        if not cand.is_file() or cand.is_symlink(): continue
        try: loaded = json.loads(cand.read_text(encoding="utf-8", errors="replace"))
        except Exception: continue
        tickets = loaded if isinstance(loaded, list) else (loaded.get("tickets") if isinstance(loaded, dict) else [])
        for t in reversed(tickets if isinstance(tickets, list) else []):
            if not isinstance(t, dict) or cid not in {str(k or "").strip() for k in (t.get("target_conversation_id"), t.get("claimed_by_conversation_id"), t.get("conversation_id"), t.get("session_id"))}: continue
            pid, ws = pid or str(t.get("project_id") or "").strip(), ws or _strip_ws_uri(str(t.get("workspace_path") or t.get("workspace") or ""))
            uris.extend(_strip_ws_uri(u) for u in _parse_workspace_uris(t.get("workspace_uris")) if _strip_ws_uri(u))
            if ws: uris.append(ws)
            title = title or str(t.get("title") or "").strip(); break
    return pid, ws, uris, title

def _read_conv_from_db(db_file: Path, cid: str) -> tuple[str, list[str], str]:
    """Read-only SQLite lookup of (project_id, workspace_uris, title) in conversation_summaries."""
    if not db_file.is_file(): return "", [], ""
    try:
        with closing(sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=2.0)) as con:
            row = con.execute("SELECT project_id, workspace_uris, title FROM conversation_summaries WHERE conversation_id = ? LIMIT 1", (cid,)).fetchone()
        if row: return str(row[0] or "").strip(), [_strip_ws_uri(u) for u in _parse_workspace_uris(row[1]) if _strip_ws_uri(u)], str(row[2] or "").strip()
    except Exception: pass
    return "", [], ""

def resolve_conv_project_and_workspace(conv_id: str, workspace_hint: str = "") -> tuple[str, str, list[str]]:
    """Read-only lookup of `(project_id, primary_workspace, workspace_uris)` without mutating SESSION_STATE."""
    from agy_nexus.sessions import _load_projects_map, pick_primary_workspace_uri, resolve_canonical_project_for_workspace
    cid, ws_hint, pid, explicit_ws, title, ws_candidates = str(conv_id or "").strip(), _strip_ws_uri(workspace_hint), "", "", "", []
    if cid:
        with (getattr(cfg, "_STATE_LOCK", None) or suppress()):
            state = cfg.SESSION_STATE
            slot = (state.get("active_contexts") or {}).get(cid)
            if isinstance(slot, dict):
                pid, explicit_ws = str(slot.get("project_id") or "").strip(), _strip_ws_uri(str(slot.get("workspace") or ""))
                ws_candidates.extend(_strip_ws_uri(u) for u in _parse_workspace_uris(slot.get("workspace_uris")) if _strip_ws_uri(u))
                title = str(slot.get("title") or "").strip()
            pid = pid or str((state.get("session_project_map") or {}).get(cid) or "").strip()
            explicit_ws = explicit_ws or _strip_ws_uri(str((state.get("session_workspace_map") or {}).get(cid) or ""))
            ws_candidates.extend(_strip_ws_uri(u) for u in _parse_workspace_uris((state.get("session_workspace_uris_map") or {}).get(cid)) if _strip_ws_uri(u))
            title = title or str((state.get("session_title_map") or {}).get(cid) or "").strip()
        if explicit_ws: ws_candidates.insert(0, explicit_ws)
        db_pid, db_uris, db_title = _read_conv_from_db(Path(cfg.AGY_DB_FILE).expanduser(), cid)
        t_pid, t_ws, t_uris, t_title = _read_conv_from_tickets(Path(cfg.AGY_BG_DIR).expanduser(), cid)
        pid, explicit_ws, title = pid or db_pid or t_pid, explicit_ws or t_ws, title or db_title or t_title
        ws_candidates.extend([*db_uris, *t_uris])
    if ws_hint and not ws_candidates and not explicit_ws: ws_candidates.append(ws_hint)
    deduped_uris = list(dict.fromkeys(p for p in ws_candidates if p))
    primary_ws = explicit_ws or (pick_primary_workspace_uri(deduped_uris, title, pid) if deduped_uris else "")
    if not primary_ws and ws_hint:
        primary_ws = ws_hint
        if ws_hint not in deduped_uris: deduped_uris.append(ws_hint)
    if not pid and (primary_ws or deduped_uris): pid, _ = resolve_canonical_project_for_workspace(primary_ws or deduped_uris[0], "")
    if pid and not primary_ws:
        clean_proj_paths = [p for p in (_strip_ws_uri(str(x)) for x in (_load_projects_map().get(pid, {}).get("workspace_paths") or [])) if p]
        if clean_proj_paths: primary_ws = clean_proj_paths[0]; deduped_uris.extend(cp for cp in clean_proj_paths if cp not in deduped_uris)
    return pid, primary_ws, deduped_uris

_HEX_PREFIX_RE = re.compile(r"^[0-9a-f-]{6,64}$")

def _ro_db_convs(db_file: Path, *, exact_cid: str = "", prefix: str = "") -> tuple[list[tuple[str, str]], set[str]]:
    """Read-only SQLite lookup of `(conversation_id, last_modified_time)` rows and subagent IDs."""
    if not db_file.is_file(): return [], set()
    try:
        with closing(sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=2.0)) as con:
            has_parent = "parent_conversation_id" in {str(r[1]) for r in con.execute("PRAGMA table_info(conversation_summaries)").fetchall()}
            if exact_cid: rows = con.execute("SELECT conversation_id, last_modified_time FROM conversation_summaries WHERE conversation_id = ? LIMIT 1", (exact_cid,)).fetchall()
            elif prefix: rows = con.execute("SELECT conversation_id, last_modified_time FROM conversation_summaries WHERE LOWER(conversation_id) LIKE ? ORDER BY last_modified_time DESC LIMIT 50", (f"{prefix}%",)).fetchall()
            else:
                where = "WHERE (parent_conversation_id IS NULL OR parent_conversation_id = '')" if has_parent else ""
                rows = con.execute(f"SELECT conversation_id, last_modified_time FROM conversation_summaries {where} ORDER BY last_modified_time DESC LIMIT 100").fetchall()
            subs = {str(r[0] or "").strip() for r in con.execute("SELECT conversation_id FROM conversation_summaries WHERE parent_conversation_id IS NOT NULL AND parent_conversation_id != ''").fetchall() if r and r[0]} if (has_parent and not exact_cid and not prefix) else set()
            return [(str(r[0] or "").strip(), str(r[1] or "")) for r in rows], subs
    except Exception: return [], set()

def resolve_session_identifier_readonly(ident: str, *, bg_dir: Path | str | None = None) -> str:
    """Resolve `latest`/`1`, cached slot, handoff ID, UUID, or >=6 hex prefix read-only without mutating SESSION_STATE."""
    from agy_nexus.sessions import _compute_session_activity_ts, _safe_conv_subdir, validate_conv_id
    raw = str(ident or "").strip()
    if not raw or raw.upper() in ("ALL", "*", "ALL_SESSIONS"): return ""
    brain_dir, db_file, bg_path = Path(cfg.AGY_BRAIN_DIR).expanduser(), Path(cfg.AGY_DB_FILE).expanduser(), _resolve_bg_dir(bg_dir)
    def _exists(cid: str) -> bool:
        sdir = _safe_conv_subdir(brain_dir, cid) if validate_conv_id(cid) else None
        return bool((sdir and sdir.is_dir()) or _ro_db_convs(db_file, exact_cid=cid)[0])
    if (cid_norm := canonicalize_handoff_id(raw)):
        for t in reversed(_read_index_unlocked(bg_path).get("tickets") or []):
            if isinstance(t, dict) and t.get("handoff_id") == cid_norm:
                h_cid = str(t.get("claimed_by_conversation_id") or t.get("target_conversation_id") or "").strip()
                if validate_conv_id(h_cid) and _exists(h_cid): return h_cid
    is_latest = raw.lower() in ("latest", "current", "active", "recent", "top", "last")
    ident_num = "1" if is_latest else re.sub(r"^(?:session|index|item|#)\s*", "", raw, flags=re.I).strip()
    with (getattr(cfg, "_STATE_LOCK", None) or suppress()):
        idx_map = (cfg.SESSION_STATE or {}).get("session_index_map")
        mapped = str(idx_map.get(ident_num) or idx_map.get(raw) or "").strip() if isinstance(idx_map, dict) else ""
    if mapped and validate_conv_id(mapped) and _exists(mapped): return mapped
    if len(raw) >= 32 and validate_conv_id(raw) and _exists(raw): return raw
    pfx = raw.lower()
    is_hex_pfx = bool(_HEX_PREFIX_RE.match(pfx) and len(pfx.replace("-", "")) >= 6)
    if not (is_latest or ident_num == "1" or is_hex_pfx): return ""
    db_rows, subagents = _ro_db_convs(db_file, prefix=pfx if is_hex_pfx else "")
    scores, order_bonus = {}, {cid: len(db_rows) - idx for idx, (cid, _) in enumerate(db_rows) if validate_conv_id(cid)}
    for cid, db_iso in db_rows:
        if validate_conv_id(cid): scores[cid] = max(scores.get(cid, 0.0), _compute_session_activity_ts(cid, db_iso)[0])
    if brain_dir.is_dir():
        with suppress(OSError):
            for entry in brain_dir.iterdir():
                cid = entry.name
                if not cid.startswith(".") and validate_conv_id(cid) and (not is_hex_pfx or cid.lower().startswith(pfx)) and (is_hex_pfx or cid not in subagents):
                    if (sdir := _safe_conv_subdir(brain_dir, cid)) is not None and sdir.is_dir():
                        scores[cid] = max(scores.get(cid, 0.0), _compute_session_activity_ts(cid)[0])
    return max(scores, key=lambda c: (scores[c], order_bonus.get(c, 0), c)) if scores else ""

def _get_umbrella_roots() -> set[Path]:
    """Return resolved umbrella/container directories forbidden as scoped workspaces."""
    roots: set[Path] = set()
    with suppress(OSError): roots.update(p.resolve() for p in cfg.get_umbrella_roots())
    for raw in (cfg.AGY_PROJECTS_DIR, cfg.AGY_WORKSPACE_DIR, cfg.AGY_GITLAB_DIR, cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR):
        with suppress(OSError): roots.add(Path(raw).expanduser().resolve())
    return roots

def _safe_resolve(raw_path: str) -> Path | None:
    """Strip `file://` and resolve symlinks for `raw_path`, returning None if empty/invalid."""
    try: return Path(s).expanduser().resolve() if (s := _strip_ws_uri(raw_path)) else None
    except OSError: return None

def _ws_matches(ws_hint: str, known_paths: list[str]) -> bool:
    """Return True if symlink-resolved `ws_hint` sits inside a non-umbrella known workspace path."""
    ws_res, umbrella_roots = _safe_resolve(ws_hint), _get_umbrella_roots()
    if ws_res is None or ws_res in umbrella_roots: return False
    return any((p := _safe_resolve(kp)) is not None and p not in umbrella_roots and (ws_res == p or ws_res.is_relative_to(p)) for kp in known_paths)

def authorize_scoped_session_access(
    raw_token: str, *, conv_id: str, workspace_hint: str = "", bg_dir: Path | str | None = None,
    required_scope: str = "", touch: bool = True, allow_standing_fallback: bool = True,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Authorize `raw_token` against `conv_id`'s canonical project and optional `workspace_hint`."""
    from agy_nexus.sessions import _load_projects_map, resolve_canonical_project_for_workspace

    tok, cid = (raw_token.strip() if isinstance(raw_token, str) else ""), str(conv_id or "").strip()
    if not is_lease_token(tok): return False, lease_error_json("LEASE_TOKEN_INVALID", "Missing or invalid nxl_ session lease token."), None
    if not cid: return False, lease_error_json("LEASE_SESSION_REQUIRED", "Target conversation/session ID is required."), None
    conv_pid, conv_ws, conv_uris = resolve_conv_project_and_workspace(cid, "")
    if not conv_pid: return False, lease_error_json("LEASE_PROJECT_UNRESOLVED", f"Could not resolve project_id for session {cid[:8]}."), None
    umbrella_roots, conv_ws_res = _get_umbrella_roots(), _safe_resolve(conv_ws)
    if conv_ws_res is None or not conv_ws_res.exists() or conv_ws_res in umbrella_roots:
        return False, lease_error_json("LEASE_PROJECT_UNRESOLVED", f"Resolved workspace for session {cid[:8]} is missing or an umbrella root."), None
    if (ws_hint_clean := _strip_ws_uri(workspace_hint)):
        hint_res = _safe_resolve(ws_hint_clean)
        if hint_res is None or hint_res in umbrella_roots: return False, lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint {ws_hint_clean!r} is invalid or an umbrella root."), None
        hint_pid, _ = resolve_canonical_project_for_workspace(str(hint_res), "")
        if hint_pid and hint_pid != conv_pid: return False, lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint resolves to project {hint_pid!r}, expected {conv_pid!r}."), None
        proj_paths = [str(pr) for p in (_load_projects_map().get(conv_pid, {}).get("workspace_paths") or []) if (pr := _safe_resolve(str(p))) and pr not in umbrella_roots]
        if not _ws_matches(str(hint_res), [conv_ws, *conv_uris, *proj_paths]): return False, lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint {ws_hint_clean!r} does not match project {conv_pid!r}."), None
    res = validate_scoped_lease(bg_dir, tok, target_project_id=conv_pid, target_session_id=cid, required_scope=required_scope, touch=touch, allow_standing_fallback=allow_standing_fallback)
    if not res.get("ok"): return False, lease_error_json(str(res.get("code") or "LEASE_DENIED"), str(res.get("error") or "Lease denied.")), None
    return True, None, res.get("lease")
