#!/usr/bin/env python3
"""agy_nexus.lease_requests — Remote 1:1:1 Lease Approval Request Store & Wait Coordinator."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import errno, json, math, os, re, secrets, shutil, threading, time
from pathlib import Path
from typing import Any, Iterator

import agy_nexus.config as cfg
import agy_nexus.session_leases as session_leases
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock
from agy_nexus.hygiene import scrub_nxl_text, scrub_nxl_tokens
from agy_nexus.session_leases import LeaseStoreError, _ensure_bg_dir, _resolve_bg_dir, _write_mode_600

REQUESTS_FILENAME, REQUESTS_LOCK_FILENAME = "lease_requests.json", "lease_requests.lock"
REQUEST_TTL_SECONDS, MAX_PENDING_REQUESTS, DEFAULT_WAIT_SECONDS, MAX_STORED_REQUESTS = 1800.0, 5, 25.0, 50
MATCH_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_FALLBACK_LEASE_SCOPES: tuple[str, ...] = ("read_only", "read_write", "read_handoff")
_WAIT_LOCK, _WAITERS = threading.Lock(), {}  # type: ignore[var-annotated]

def _allowed_lease_scopes() -> tuple[str, ...]:
    """Return allowed lease scopes, including `read_write` even before `session_leases` reloads."""
    raw = tuple(getattr(session_leases, "ALLOWED_LEASE_SCOPES", ()) or ())
    return tuple(dict.fromkeys([*raw, *_FALLBACK_LEASE_SCOPES]))

def _resolve_request_ttl(eff_bg: Path) -> float:
    """Return request TTL in seconds, honoring monkeypatched `REQUEST_TTL_SECONDS` overrides."""
    if float(REQUEST_TTL_SECONDS) != 1800.0: return max(0.05, float(REQUEST_TTL_SECONDS))
    return float(session_leases.get_approval_window_seconds(eff_bg))

def _load_requests_doc(req_path: Path) -> dict[str, Any]:
    """Load lease_requests.json safely without following symlinks."""
    doc: dict[str, Any] = {"version": 1, "requests": []}
    if not req_path.is_file() or req_path.is_symlink(): return doc
    try:
        loaded = json.loads(req_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict) and isinstance(loaded.get("requests"), list):
            doc["requests"] = [dict(x) for x in loaded["requests"] if isinstance(x, dict)]
            return doc
    except Exception:
        with suppress(OSError):
            if req_path.stat().st_size > 0: shutil.copy2(req_path, req_path.with_name(f"lease_requests.corrupt.{int(time.time())}.json"))
    return doc

@contextmanager
def _locked_requests(bg_dir: Path | str | None = None, *, write: bool = True) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    """Lock `lease_requests.lock` with flock, load `lease_requests.json`, and persist on save."""
    bg_path = _resolve_bg_dir(bg_dir)
    req_path, lock_path, state = bg_path / REQUESTS_FILENAME, bg_path / REQUESTS_LOCK_FILENAME, {"save": False}
    if req_path.is_symlink() or lock_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {req_path.name}")
    if not write and not req_path.is_file():
        yield {"version": 1, "requests": []}, req_path, state; return
    _ensure_bg_dir(bg_path)
    try: fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP: raise LeaseStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if req_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {req_path.name}")
            doc = _load_requests_doc(req_path)
            yield doc, req_path, state
            if write and state["save"]: _write_mode_600(req_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally: flock(lf.fileno(), LOCK_UN)

def _safe_exp(rec: dict[str, Any]) -> float:
    """Parse `expires_at` as a finite float, failing closed to `0.0` (expired)."""
    try: val = float(rec.get("expires_at") or 0.0)
    except (TypeError, ValueError, OverflowError): return 0.0
    return val if math.isfinite(val) else 0.0

def _prune_requests(requests: list[dict[str, Any]], now_ts: float) -> tuple[list[dict[str, Any]], bool, list[tuple[str, str]]]:
    """Expire stale PENDING records and bound stored historical entries."""
    changed, pending, closed, expired = False, [], [], []
    for rec in requests:
        if rec.get("status") == "PENDING" and not ((exp := _safe_exp(rec)) > 0.0 and now_ts < exp):
            rec["status"], rec["resolved_at"], changed = "EXPIRED", rec.get("resolved_at") or now_ts, True
            expired.append((str(rec.get("request_id") or ""), str(rec.get("match_code") or "")))
        (pending if rec.get("status") == "PENDING" else closed).append(rec)
    if len(closed) > MAX_STORED_REQUESTS:
        closed = sorted(closed, key=lambda r: float(r.get("created_at") or 0.0))[-MAX_STORED_REQUESTS:]; changed = True
    return [*closed, *pending], changed, expired

def _prune_waiters_locked(now_ts: float) -> None:
    """Drop stale waiters past expiry grace regardless of terminal status while `_WAIT_LOCK` is held."""
    for rid in [k for k, w in _WAITERS.items() if now_ts >= float(w.get("expires_at") or 0.0) + 60.0]: _WAITERS.pop(rid, None)

def clear_waiters(*, lease_id: str = "", clear_all: bool = False) -> int:
    """Clear matching or all in-memory waiter slots so revoked/locked leases never retain plaintext tokens."""
    lid = str(lease_id or "").strip()
    with _WAIT_LOCK:
        if clear_all: cnt = len(_WAITERS); _WAITERS.clear(); return cnt
        dead = [k for k, w in _WAITERS.items() if lid and isinstance(w.get("lease"), dict) and str(w["lease"].get("lease_id") or "") == lid]
        for k in dead: _WAITERS.pop(k, None)
        return len(dead)

def _sanitize_chat_label(chat_label: str, caller: str, conv_id: str) -> str:
    """Normalize chat_label (max 80 chars trimmed), falling back to caller_project[:32] or session_id[:8]."""
    cleaned = scrub_nxl_text(re.sub(r"[\r\n\t]+", " ", str(chat_label or "")).strip())[:80].strip()
    clean_caller = scrub_nxl_text(caller) if caller else ""
    return cleaned or (clean_caller[:32].strip() if clean_caller else "") or conv_id[:8]

def _sanitize_request(rec: dict[str, Any], now_ts: float) -> dict[str, Any]:
    """Return non-secret lease request summary (never contains plaintext token)."""
    exp, status = _safe_exp(rec), str(rec.get("status") or "PENDING")
    if status == "PENDING" and not (exp > 0.0 and now_ts < exp): status = "EXPIRED"
    is_disc = bool(rec.get("discovery", False))
    req_kind = str(rec.get("request_kind") or ("discovery" if is_disc else "direct"))
    created_at, raw_aw = float(rec.get("created_at") or 0.0), rec.get("approval_window_seconds")
    aw_s = int(raw_aw) if raw_aw is not None else (max(0, int(round(exp - created_at))) or session_leases.DEFAULT_APPROVAL_WINDOW_SECONDS)
    out = {
        "request_id": str(rec.get("request_id") or ""), "match_code": str(rec.get("match_code") or ""), "status": status,
        "caller_project": str(rec.get("caller_project") or ""), "project_id": str(rec.get("project_id") or ""), "project_name": str(rec.get("project_name") or ""),
        "session_id": str(rec.get("session_id") or ""), "short_session_id": str(rec.get("short_session_id") or ""), "session_title": str(rec.get("session_title") or ""),
        "chat_label": str(rec.get("chat_label") or ""), "scope": str(rec.get("scope") or "read_only"), "standing": bool(rec.get("standing", False)),
        "revisit_seconds": rec.get("revisit_seconds"), "approval_window_seconds": aw_s, "request_kind": req_kind, "discovery": is_disc,
        "requested_query": str(rec.get("requested_query") or ""), "requested_slug": str(rec.get("requested_slug") or ""), "workspace_path": str(rec.get("workspace_path") or ""),
        "create_new_project": bool(rec.get("create_new_project", False)), "reason": str(rec.get("reason") or ""), "created_at": created_at, "expires_at": exp,
        "remaining_s": max(0, int(round(exp - now_ts))) if status == "PENDING" else 0, "resolved_at": rec.get("resolved_at"), "lease_id": str(rec.get("lease_id") or ""),
    }
    for k in ("standing_lease_id", "upgrade_from_lease_id", "requested_scope"):
        if rec.get(k): out[k] = str(rec.get(k) or "")
    if isinstance(lo := rec.get("last_origin"), dict): from agy_nexus.dual_leases import _sanitize_last_origin; (s_lo := _sanitize_last_origin(lo)) and out.__setitem__("last_origin", s_lo)
    return scrub_nxl_tokens(out)

def _publish_lease_request_event(*, request_id: str, match_code: str, caller_project: str, pid: str, project_name: str, conv_id: str, session_title: str, reason: str,
    expires_at: float, eff_bg: Path, chat_label: str = "", scope: str = "read_only", standing: bool = False, request_kind: str = "direct",
    requested_query: str = "", discovery: bool = False, approval_window_seconds: int | None = None, requested_slug: str = "", workspace_path: str = "") -> None:
    """Lazily emit a `lease_approval` relay_bus event (best-effort)."""
    with suppress(Exception):
        from agy_nexus import relay_bus
        clean_caller, clean_project = scrub_nxl_text(str(caller_project or "").strip()), scrub_nxl_text(str(project_name or "").strip())
        clean_title, clean_reason = scrub_nxl_text(str(session_title or "").strip()), scrub_nxl_text(str(reason or "").strip())
        clean_query, slug_lbl = scrub_nxl_text(str(requested_query or "").strip())[:120], scrub_nxl_text(str(requested_slug or pid or "").strip())
        lbl = _sanitize_chat_label(chat_label, clean_caller, conv_id or slug_lbl)
        sc = scrub_nxl_text(str(scope or "read_only").strip().lower() or "read_only")
        is_standing, req_kind = bool(standing), str(request_kind or "").strip().lower() or ("discovery" if discovery else "direct")
        is_disc = bool(discovery) or req_kind == "discovery"
        tier_label = f"standing {sc}" if is_standing else sc
        if req_kind == "new_project":
            title_str = scrub_nxl_text(f"New Project Approval · Code {match_code}")
            body_str = scrub_nxl_text(f"{lbl} requests {tier_label} to create & mount {clean_project or slug_lbl} ({slug_lbl})" + (f" — {clean_reason}" if clean_reason else ""))
        elif is_disc:
            title_str = scrub_nxl_text(f"Discovery Approval: {lbl}")
            body_str = scrub_nxl_text(f"{lbl} requests {tier_label} ({match_code}) — {clean_reason or clean_query or 'Browse projects & sessions'}")
        elif req_kind == "write_upgrade":
            title_str = scrub_nxl_text(f"Write Step-Up: {clean_project or pid}")
            body_str = scrub_nxl_text(f"{clean_caller} [{lbl}] requests {tier_label} step-up on {clean_title or conv_id[:8]} ({match_code})")
        else:
            title_str = scrub_nxl_text(f"Lease Approval: {clean_project or pid}")
            body_str = scrub_nxl_text(f"{clean_caller} [{lbl}] requests {tier_label} on {clean_title or conv_id[:8]} ({match_code})")
        defaults = session_leases.get_lease_defaults(eff_bg)
        aw_s = int(approval_window_seconds) if approval_window_seconds is not None else int(round(_resolve_request_ttl(eff_bg)))
        data = scrub_nxl_tokens({
            "request_id": request_id, "match_code": match_code, "caller_project": clean_caller[:80], "project_id": pid,
            "project_name": (clean_project or pid)[:80], "session_id": conv_id, "short_session_id": conv_id[:8],
            "session_title": (clean_title or conv_id[:8])[:120], "chat_label": lbl[:80], "scope": sc, "standing": is_standing,
            "request_kind": req_kind, "discovery": is_disc, "requested_query": clean_query, "requested_slug": slug_lbl,
            "workspace_path": str(workspace_path or ""), "approval_window_seconds": aw_s, "tag": f"nexus-{request_id}",
            "default_duration_hours": int(defaults.get("max_duration_hours", 4)), "default_revisit_seconds": int(defaults.get("revisit_seconds", 3600)),
            "reason": clean_reason[:200], "expires_at": expires_at,
        })
        relay_bus.publish_event("lease_approval", title=title_str, body=body_str, severity="action", url=scrub_nxl_text(f"/web/approve?lease_request={request_id}"), data=data, dedupe_key=request_id, cooldown_s=0, bg_dir=eff_bg)

def _publish_lease_resolved_sse(request_id: str, status: str, match_code: str) -> None:
    """Lazily broadcast SSE control notification for resolved lease request (best-effort)."""
    with suppress(Exception):
        from agy_nexus import relay_bus
        relay_bus.publish_sse_control("lease_request_resolved", scrub_nxl_tokens({"request_id": request_id, "status": status, "match_code": match_code}))

def _dismiss_lease_notice(request_id: str, bg_dir: Path | str | None = None) -> None:
    """Lazily dismiss persisted `lease_approval` notice for `request_id` (best-effort)."""
    with suppress(Exception):
        from agy_nexus import relay_bus
        relay_bus.dismiss_notice_by_dedupe_key(request_id, bg_dir=bg_dir, lease_only=True)

def _emit_lease_resolved(items: list[tuple[str, str]], bg_dir: Path | str | None = None, status: str = "EXPIRED") -> None:
    """Dismiss notices and emit SSE resolved frames for expired/resolved requests outside store locks."""
    for rid, mc in items: _dismiss_lease_notice(rid, bg_dir); _publish_lease_resolved_sse(rid, status, mc)

def _err(status: str, error: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "locked": True, "status": status, "error": scrub_nxl_text(error), **scrub_nxl_tokens(extra)}

def _wake_waiter(request_id: str, *, status: str, expires_at: float, token: str = "", lease: dict[str, Any] | None = None, error: str = "") -> None:
    """Update in-memory waiter state and signal its threading.Event under `_WAIT_LOCK`."""
    with _WAIT_LOCK:
        slot = _WAITERS.setdefault(request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at})
        slot["status"] = status
        if token: slot["token"], slot["lease"] = token, scrub_nxl_tokens(lease) if isinstance(lease, dict) else lease
        if error: slot["error"] = scrub_nxl_text(error)
        slot["event"].set()

def _resolve_terminal_status(request_id: str, status: str, match_code: str) -> dict[str, Any] | None:
    """Return terminal payload for APPROVED/DENIED/EXPIRED status, popping waiter if present."""
    if status in ("DENIED", "EXPIRED"):
        with _WAIT_LOCK: _WAITERS.pop(request_id, None)
        msg = "Remote lease request denied by user." if status == "DENIED" else "Remote lease request expired before approval."
        return _err(status, msg, request_id=request_id, match_code=match_code)
    if status == "APPROVED":
        with _WAIT_LOCK:
            slot = _WAITERS.get(request_id)
            if slot and slot.get("token"):
                _WAITERS.pop(request_id, None)
                return {"ok": True, "locked": False, "status": "APPROVED", "request_id": request_id, "match_code": match_code, "token": slot["token"], "lease": slot["lease"]}
        return _err("TOKEN_UNAVAILABLE", "Lease was approved earlier, but the in-memory token is no longer available.", request_id=request_id, match_code=match_code)
    return None

def _collect_wait_outcome(request_id: str, match_code: str, expires_at: float, eff_bg: Path) -> dict[str, Any]:
    """Inspect in-memory waiter and disk record after waiting for approval."""
    with _WAIT_LOCK: slot = _WAITERS.get(request_id); w_status = str(slot.get("status") or "") if slot else ""
    if (res := _resolve_terminal_status(request_id, w_status, match_code)) is not None: return res
    now_ts, expired = time.time(), []
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        rec = next((r for r in doc["requests"] if r.get("request_id") == request_id), None)
        rec_exp = _safe_exp(rec) if rec else 0.0
        if rec and rec.get("status") == "PENDING" and not (rec_exp > 0.0 and now_ts < rec_exp):
            rec["status"], rec["resolved_at"], state["save"] = "EXPIRED", now_ts, True
            expired.append((request_id, str(rec.get("match_code") or match_code)))
        disk_status = str(rec.get("status") or "EXPIRED") if rec else "EXPIRED"
        req_kind = str(rec.get("request_kind") or ("discovery" if rec.get("discovery") else "direct")) if rec else "direct"
        is_disc = (bool(rec.get("discovery", False)) or req_kind == "discovery") if rec else False
        pname = str(rec.get("project_name") or "") if (rec and not is_disc) else ""
        req_slug = str(rec.get("requested_slug") or "") if rec else ""
    _emit_lease_resolved(expired, eff_bg)
    eff_status = "EXPIRED" if (disk_status == "PENDING" and not (math.isfinite(expires_at) and expires_at > 0.0 and now_ts < expires_at)) else disk_status
    if (res := _resolve_terminal_status(request_id, eff_status, match_code)) is not None: return res
    from agy_nexus import lease_discovery
    base = {"request_id": request_id, "match_code": match_code, "expires_at": expires_at}
    if is_disc:
        out = lease_discovery.build_discovery_pending_payload(base); out["request_kind"], out["discovery_mode"] = "discovery", True; return out
    if req_kind == "new_project":
        return lease_discovery.build_new_project_pending_payload({**base, "project_name": pname, "requested_slug": req_slug}, slug=req_slug, project_name=pname, bg_dir=eff_bg)
    if req_kind == "write_upgrade":
        out = lease_discovery.build_write_upgrade_pending_payload(base, project_name=pname); out["request_kind"] = "write_upgrade"
        if pname: out["project_name"] = scrub_nxl_text(pname)
        return out
    return {"ok": False, "locked": True, "status": "PENDING_TIMEOUT", "request_kind": req_kind, **base, "hint": f"Approval pending on Overwatch (code {match_code}); call unlock_sessions(request_lease_session='{request_id}') to resume waiting."}

def _resume_lease_request(request_id: str, *, eff_bg: Path, timeout_s: float) -> dict[str, Any]:
    """Resume waiting on an existing `lreq_*` lease approval request."""
    now_ts, rec_meta = time.time(), None
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        doc["requests"], changed, expired = _prune_requests(doc["requests"], now_ts)
        rec = next((r for r in doc["requests"] if r.get("request_id") == request_id), None)
        if changed: state["save"] = True
        if rec is not None: rec_meta = str(rec.get("status") or ""), str(rec.get("match_code") or ""), _safe_exp(rec)
    _emit_lease_resolved(expired, eff_bg)
    if rec_meta is None: return _err("REQUEST_NOT_FOUND", f"Lease request '{request_id}' not found.", request_id=request_id)
    status, match_code, expires_at = rec_meta
    if (res := _resolve_terminal_status(request_id, status, match_code)) is not None: return res
    with _WAIT_LOCK:
        slot = _WAITERS.setdefault(request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at})
        ev = slot["event"]
    ev.wait(timeout=min(max(0.01, float(timeout_s)), max(0.01, expires_at - time.time())))
    return _collect_wait_outcome(request_id, match_code, expires_at, eff_bg)
_DISC_GENERIC_WORDS = frozenset({"discover", "pick", "browse", "auto", "select", "choose", "find", "search", "list", "tree"})

def _zero_session_meta(caller: str, pid: str, pname: str, ws: str, chat_label: str, reason: str) -> dict[str, Any]:
    """Build resolved metadata dict for a zero-session project target."""
    clean_name = scrub_nxl_text(pname or pid)
    return {"caller": caller, "pid": pid, "project_name": clean_name, "conv_id": "", "session_title": scrub_nxl_text(f"{clean_name} (Zero-session project)"), "chat_label": _sanitize_chat_label(chat_label, caller, pid), "reason": scrub_nxl_text(str(reason or "").strip()), "workspace_path": ws, "requested_slug": "", "create_new_project": False}

def _resolve_direct_request_meta(
    caller_project: str, ident: str, reason: str, chat_label: str, eff_bg: Path, *, req_kind: str = "direct", target_project: str = "",
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Validate and resolve target session/project metadata for non-discovery lease requests."""
    from agy_nexus import lease_discovery, target_resolver
    from agy_nexus.sessions import _load_projects_map
    if req_kind == "new_project":
        raw_slug = str(target_project or ident or caller_project or "").strip()
        m_pfx = lease_discovery._NEW_PROJ_PREFIX_RE.match(raw_slug)
        ok_s, slug, target_dir, err_s = lease_discovery.validate_greenfield_project_slug(m_pfx.group(1) if m_pfx else raw_slug)
        if not ok_s or target_dir is None: return _err("LEASE_INVALID_PROJECT_SLUG", err_s), {}
        caller = scrub_nxl_text(str(caller_project or "").strip()) or slug
        human_pname = scrub_nxl_text(target_resolver.humanize_repo_slug(slug))
        eff_reason = scrub_nxl_text(str(reason or "").strip()) or f"Create and mount new project {human_pname} ({slug})"
        return None, {"caller": caller, "pid": slug, "project_name": human_pname, "conv_id": "", "session_title": f"Create & mount {human_pname}", "chat_label": _sanitize_chat_label(chat_label, caller, slug), "reason": eff_reason, "workspace_path": str(target_dir), "requested_slug": slug, "create_new_project": True}
    caller = scrub_nxl_text(str(caller_project or "").strip())
    if not caller: return _err("CALLER_PROJECT_REQUIRED", "caller_project is required when requesting a remote lease."), {}
    if ident.upper() in ("ALL", "*", "ALL_SESSIONS"): return _err("INVALID_SESSION_TARGET", "session_identifier must identify a specific session (cannot be empty or ALL)."), {}
    if not ident or ident.lower() in ("latest", "current", "active", "recent", "top", "last", "1"):
        hint = str(target_project or caller_project or "").strip()
        z_pid, z_pname = lease_discovery._resolve_project_from_hint(hint)
        if z_pid and not lease_discovery._pick_latest_session_for_project(z_pid) and (z_ws := lease_discovery._pick_project_workspace_dir(z_pid, z_pname)):
            return None, _zero_session_meta(caller, z_pid, z_pname, z_ws, chat_label, reason)
        if not ident and not z_pid:
            ok_s, valid_slug, target_dir, _ = lease_discovery.validate_greenfield_project_slug(hint)
            if ok_s and target_dir is not None and target_dir.is_dir() and target_dir not in session_leases._get_umbrella_roots():
                return None, _zero_session_meta(caller, valid_slug, target_resolver.humanize_repo_slug(valid_slug) or valid_slug, str(target_dir), chat_label, reason)
        if not ident: return _err("INVALID_SESSION_TARGET", "session_identifier must identify a specific session (cannot be empty or ALL)."), {}
    conv_id = session_leases.resolve_session_identifier_readonly(ident, bg_dir=eff_bg)
    if not conv_id: return _err("SESSION_NOT_FOUND", f"Could not resolve target session identifier {ident!r}."), {}
    pid, ws, _uris = session_leases.resolve_conv_project_and_workspace(conv_id)
    umbrella_roots, ws_res = session_leases._get_umbrella_roots(), session_leases._safe_resolve(ws)
    if not pid or ws_res is None or not ws_res.exists() or ws_res in umbrella_roots:
        return _err("LEASE_PROJECT_UNRESOLVED", f"Could not resolve valid project/workspace for session {conv_id[:8]}."), {}
    _, _, db_title = session_leases._read_conv_from_db(Path(cfg.AGY_DB_FILE).expanduser(), conv_id)
    _, _, _, t_title = session_leases._read_conv_from_tickets(eff_bg, conv_id)
    project_name = scrub_nxl_text(str(_load_projects_map().get(pid, {}).get("name") or pid).strip())
    session_title = scrub_nxl_text((db_title or t_title or "").strip())
    return None, {"caller": caller, "pid": pid, "project_name": project_name, "conv_id": conv_id, "session_title": session_title, "chat_label": _sanitize_chat_label(chat_label, caller, conv_id), "reason": scrub_nxl_text(str(reason or "").strip()), "workspace_path": str(ws_res), "requested_slug": "", "create_new_project": False}

def create_and_wait_lease_request(caller_project: str = "", session_identifier: str = "", reason: str = "", *, bg_dir: Path | str | None = None, timeout_s: float = DEFAULT_WAIT_SECONDS,
    chat_label: str = "", scope: str = "read_only", standing: bool = False, request_kind: str = "", search_query: str = "",
    target_session: str = "", target_project: str = "", upgrade_from_lease_id: str = "") -> dict[str, Any]:
    """Create (or resume `lreq_*`) remote 1:1:1 lease approval request and wait up to `timeout_s`."""
    ident, eff_bg = str(session_identifier or "").strip(), _resolve_bg_dir(bg_dir)
    if ident.startswith("lreq_"): return _resume_lease_request(ident, eff_bg=eff_bg, timeout_s=timeout_s)
    is_standing, allowed_scopes = bool(standing), _allowed_lease_scopes()
    req_kind = str(request_kind or "").strip().lower() or "direct"
    is_disc = req_kind == "discovery"
    ws_path, req_slug, is_np = "", "", False
    if is_disc:
        eff_scope = "read_only"
        caller = scrub_nxl_text(str(caller_project or "").strip()) or scrub_nxl_text(str(chat_label or "").strip()) or "Discovery"
        pid, project_name, conv_id, session_title = "", "Discovery (All Projects)", "", "Unpinned Read-Only Discovery"
        raw_q = search_query or target_project or target_session or (ident if ident.lower() not in _DISC_GENERIC_WORDS else "")
        clean_query = scrub_nxl_text(str(raw_q).strip())[:120]
        clean_reason = scrub_nxl_text(str(reason or "").strip()) or (f"Discovery: {clean_query}" if clean_query else "Cold-start read-only directory discovery")
        clean_chat_label = _sanitize_chat_label(chat_label, caller, conv_id)
    else:
        eff_scope = scope.strip().lower() if isinstance(scope, str) else ""
        if eff_scope not in allowed_scopes: return _err("INVALID_LEASE_SCOPE", f"scope must be one of {allowed_scopes}, got {scope!r}.")
        if is_standing and not is_disc and eff_scope != "read_only": return _err("INVALID_LEASE_SCOPE", "Standing leases only allow scope='read_only'.")
        err_res, meta = _resolve_direct_request_meta(caller_project, ident, reason, chat_label, eff_bg, req_kind=req_kind, target_project=target_project)
        if err_res is not None: return err_res
        caller, pid, project_name, conv_id, session_title = meta["caller"], meta["pid"], meta["project_name"], meta["conv_id"], meta["session_title"]
        clean_chat_label, clean_reason, ws_path, req_slug, is_np, clean_query = meta["chat_label"], meta["reason"], meta["workspace_path"], meta["requested_slug"], bool(meta["create_new_project"]), ""
    now_ts, too_many = time.time(), False
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        doc["requests"], changed, expired = _prune_requests(doc["requests"], now_ts)
        if len([r for r in doc["requests"] if r.get("status") == "PENDING"]) >= MAX_PENDING_REQUESTS:
            if changed: state["save"] = True
            too_many = True
        else:
            request_id, match_code = f"lreq_{secrets.token_hex(6)}", "".join(secrets.choice(MATCH_CODE_ALPHABET) for _ in range(4))
            ttl_seconds = _resolve_request_ttl(eff_bg)
            approval_window_s, expires_at = int(round(ttl_seconds)), now_ts + ttl_seconds
            with _WAIT_LOCK:
                _prune_waiters_locked(now_ts)
                ev = _WAITERS.setdefault(request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at})["event"]
            req_record = scrub_nxl_tokens({
                "request_id": request_id, "match_code": match_code, "status": "PENDING", "caller_project": caller[:80], "project_id": pid,
                "project_name": (project_name or pid)[:80], "session_id": conv_id, "short_session_id": conv_id[:8], "session_title": (session_title or (conv_id[:8] if conv_id else ""))[:120],
                "chat_label": clean_chat_label, "scope": eff_scope, "standing": is_standing, "revisit_seconds": None, "approval_window_seconds": approval_window_s,
                "request_kind": req_kind, "discovery": is_disc, "requested_query": clean_query, "requested_slug": req_slug, "workspace_path": ws_path,
                "create_new_project": is_np, "upgrade_from_lease_id": "" if (is_disc or req_kind == "new_project") else str(upgrade_from_lease_id or "").strip(),
                "reason": clean_reason[:200], "created_at": now_ts, "expires_at": expires_at, "resolved_at": None, "lease_id": "",
            })
            doc["requests"].append(req_record); state["save"] = True
    _emit_lease_resolved(expired, eff_bg)
    if too_many: return _err("TOO_MANY_PENDING_REQUESTS", f"Maximum {MAX_PENDING_REQUESTS} pending lease requests already open.")
    _publish_lease_request_event(request_id=request_id, match_code=match_code, caller_project=caller, pid=pid, project_name=project_name, conv_id=conv_id, session_title=session_title, reason=clean_reason, expires_at=expires_at, eff_bg=eff_bg, chat_label=clean_chat_label, scope=eff_scope, standing=is_standing, request_kind=req_kind, requested_query=clean_query, discovery=is_disc, approval_window_seconds=approval_window_s, requested_slug=req_slug, workspace_path=ws_path)
    ev.wait(timeout=max(0.01, float(timeout_s)))
    return _collect_wait_outcome(request_id, match_code, expires_at, eff_bg)

def _resolve_coissued_standing_lease(eff_bg: Path, rec: dict[str, Any], req_match_code: str) -> str:
    """Reuse an active standing `read_only` lease on the same project+chat/session, or issue one."""
    pid, sid, lbl = str(rec.get("project_id") or "").strip(), str(rec.get("session_id") or "").strip(), str(rec.get("chat_label") or "").strip()
    for item in session_leases.list_active_leases(eff_bg):
        if not bool(item.get("standing")) or str(item.get("scope") or "read_only") != "read_only" or str(item.get("project_id") or "").strip() != pid: continue
        item_sids = {str(item.get("session_id") or "").strip(), *(str(s).strip() for s in (item.get("session_ids") or []))} - {""}
        if (sid and sid in item_sids) or (lbl and str(item.get("chat_label") or "").strip() == lbl): return str(item.get("lease_id") or "")
    co_issued = session_leases.issue_session_lease(eff_bg, project_id=rec["project_id"], session_id=rec["session_id"], project_name=rec["project_name"], duration_hours=None, revisit_seconds=None, scope="read_only", chat_label=lbl, standing=True, match_code=req_match_code, workspace_path=str(rec.get("workspace_path") or ""))
    return str((co_issued.get("lease") or {}).get("lease_id") or "")

def _bootstrap_new_project_on_approve(rec: dict[str, Any]) -> tuple[dict[str, Any] | None, str, str, str]:
    """Re-validate greenfield slug/path and call host bridge `ensure-project` strictly on approval."""
    from agy_nexus import lease_discovery, target_resolver
    from agy_nexus.sessions import resolve_canonical_project_for_workspace
    ok_slug, valid_slug, target_dir, slug_err = lease_discovery.validate_greenfield_project_slug(str(rec.get("requested_slug") or rec.get("project_id") or ""))
    if not ok_slug or target_dir is None:
        return {"ok": False, "code": "LEASE_INVALID_PROJECT_SLUG", "error": scrub_nxl_text(slug_err or "Invalid new project slug.")}, "", "", ""
    human_pname = scrub_nxl_text(str(rec.get("project_name") or "").strip() or target_resolver.humanize_repo_slug(valid_slug))
    bridge_res = target_resolver.post_host_bridge({"action": "ensure-project", "project_id": "", "project_name": human_pname, "workspace_path": str(target_dir), "create_new_project": True, "default_branch": "main"})
    if not isinstance(bridge_res, dict) or not bridge_res.get("ok"):
        return {"ok": False, "code": "PROJECT_BOOTSTRAP_FAILED", "error": scrub_nxl_text(str((bridge_res or {}).get("error") or "Failed to bootstrap project directory."))}, "", "", ""
    eff_ws = str(bridge_res.get("workspace_path") or target_dir).strip() or str(target_dir)
    eff_pid, eff_pname = str(bridge_res.get("project_id") or "").strip(), scrub_nxl_text(str(bridge_res.get("project_name") or human_pname).strip() or human_pname)
    if not eff_pid:
        res_pid, res_pname = resolve_canonical_project_for_workspace(eff_ws, eff_pname)
        eff_pid, eff_pname = res_pid or valid_slug, scrub_nxl_text(res_pname or eff_pname)
    return None, eff_pid, eff_pname, eff_ws

def _check_pending_request(doc: dict[str, Any], rid: str, now_ts: float, state: dict[str, bool], expired_out: list[tuple[str, str]] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Locate `rid` and verify it is PENDING and non-expired, else return `(None, error_dict)`."""
    rec = next((r for r in doc["requests"] if r.get("request_id") == rid), None)
    if rec is None: return None, {"ok": False, "code": "REQUEST_NOT_FOUND", "error": scrub_nxl_text(f"Lease request '{rid}' not found.")}
    if rec.get("status") != "PENDING": return None, {"ok": False, "code": "REQUEST_ALREADY_RESOLVED", "error": scrub_nxl_text(f"Lease request '{rid}' is already {rec.get('status')}.")}
    exp = _safe_exp(rec)
    if not (exp > 0.0 and now_ts < exp):
        rec["status"], rec["resolved_at"], state["save"] = "EXPIRED", now_ts, True
        _wake_waiter(rid, status="EXPIRED", expires_at=exp)
        if expired_out is not None: expired_out.append((rid, str(rec.get("match_code") or "")))
        return None, {"ok": False, "code": "REQUEST_EXPIRED", "error": scrub_nxl_text(f"Lease request '{rid}' has expired.")}
    return rec, None

def _commit_request_response(eff_bg: Path, rec: dict[str, Any], state: dict[str, bool], *, rid: str, act: str, now_ts: float, is_disc: bool, eff_scope: str, eff_standing: bool, eff_duration_hours: int | None, eff_revisit: int | None, also_standing_read_only: bool) -> tuple[str, dict[str, Any], str]:
    """Mutate `rec`, issue lease(s) on approval, mark save, and wake in-memory waiter."""
    for field in ("caller_project", "project_name", "session_title", "chat_label", "reason"):
        if isinstance(rec.get(field), str): rec[field] = scrub_nxl_text(rec[field])
    exp, standing_lease_id = _safe_exp(rec), ""
    if act == "approve":
        req_match_code = str(rec.get("match_code") or "")
        issue_kw = dict(project_id="", session_id="", project_name="", discovery=True) if is_disc else dict(project_id=rec["project_id"], session_id=rec["session_id"], project_name=rec["project_name"], workspace_path=str(rec.get("workspace_path") or ""))
        issued = session_leases.issue_session_lease(eff_bg, duration_hours=eff_duration_hours, revisit_seconds=eff_revisit, scope="read_only" if is_disc else eff_scope, chat_label=str(rec.get("chat_label") or ""), standing=eff_standing, match_code=req_match_code, **issue_kw)
        if not is_disc and not eff_standing and also_standing_read_only: standing_lease_id = _resolve_coissued_standing_lease(eff_bg, rec, req_match_code)
        new_status = "APPROVED"
        rec["status"], rec["resolved_at"], rec["lease_id"], rec["scope"], rec["standing"] = new_status, now_ts, issued["lease"]["lease_id"], eff_scope, eff_standing
        rec["revisit_seconds"] = None if eff_standing else issued["lease"].get("revisit_window_s")
        if standing_lease_id: rec["standing_lease_id"] = standing_lease_id
        _wake_waiter(rid, status=new_status, expires_at=exp, token=issued["token"], lease=issued["lease"])
    else:
        new_status = "DENIED"
        rec["status"], rec["resolved_at"], rec["scope"], rec["standing"] = new_status, now_ts, eff_scope, eff_standing
        if eff_revisit is not None: rec["revisit_seconds"] = eff_revisit
        _wake_waiter(rid, status=new_status, expires_at=exp, error="Remote lease request denied by user.")
    state["save"] = True
    return new_status, _sanitize_request(rec, now_ts), standing_lease_id

def respond_lease_request(request_id: str, action: str, *, duration_hours: int | None = None, scope: str | None = None, revisit_seconds: int | None = None,
    standing: bool | None = None, also_standing_read_only: bool = False, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Approve or deny a pending remote lease request, issuing a scoped lease in-memory only on approval."""
    rid, act = str(request_id or "").strip(), str(action or "").strip().lower()
    if act not in ("approve", "deny"): raise ValueError("action must be 'approve' or 'deny'.")
    allowed_scopes = _allowed_lease_scopes()
    if scope and str(scope).strip().lower() not in allowed_scopes: raise ValueError(scrub_nxl_text(f"scope must be one of {allowed_scopes}, got {scope!r}."))
    eff_bg, now_ts, boot_snapshot, expired = _resolve_bg_dir(bg_dir), time.time(), None, []
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        rec, err = _check_pending_request(doc, rid, now_ts, state, expired)
        if err is None and rec is not None:
            req_kind = str(rec.get("request_kind") or "").strip().lower()
            is_disc, is_new_proj = bool(rec.get("discovery")) or req_kind == "discovery", req_kind == "new_project" or bool(rec.get("create_new_project"))
            req_scope = "read_only" if is_disc else (str(scope).strip().lower() if scope is not None and str(scope).strip() else "")
            explicit_timed = act == "approve" and (duration_hours is not None or (bool(req_scope) and req_scope != "read_only"))
            eff_standing = (bool(rec.get("standing", False)) and not explicit_timed) if standing is None else bool(standing)
            eff_scope = "read_only" if is_disc else (req_scope or str(rec.get("scope") or "read_only").strip().lower())
            if eff_scope not in allowed_scopes: raise ValueError(scrub_nxl_text(f"scope must be one of {allowed_scopes}, got {eff_scope!r}."))
            if eff_standing and eff_scope != "read_only": raise ValueError("Standing leases only allow scope='read_only'.")
            eff_duration_hours = None if eff_standing else (session_leases._parse_allowed_int(duration_hours, session_leases.ALLOWED_LEASE_HOURS, "duration_hours") if act == "approve" and duration_hours is not None else duration_hours)
            eff_revisit = None if eff_standing else (session_leases._parse_allowed_int(revisit_seconds, session_leases.ALLOWED_REVISIT_SECONDS, "revisit_seconds") if revisit_seconds is not None else None)
            if act == "approve" and is_new_proj: boot_snapshot = dict(rec)
            else: new_status, sanitized, standing_lease_id = _commit_request_response(eff_bg, rec, state, rid=rid, act=act, now_ts=now_ts, is_disc=is_disc, eff_scope=eff_scope, eff_standing=eff_standing, eff_duration_hours=eff_duration_hours, eff_revisit=eff_revisit, also_standing_read_only=also_standing_read_only)
    _emit_lease_resolved(expired, eff_bg)
    if err is not None: return err  # type: ignore[return-value]
    if boot_snapshot is not None:
        boot_err, eff_pid, eff_pname, eff_ws = _bootstrap_new_project_on_approve(boot_snapshot)
        if boot_err is not None: return boot_err
        now_ts = time.time()
        with _locked_requests(eff_bg, write=True) as (doc, _, state):
            rec, err = _check_pending_request(doc, rid, now_ts, state, expired)
            if err is None and rec is not None:
                rec["project_id"], rec["project_name"], rec["workspace_path"], rec["session_id"], rec["short_session_id"] = eff_pid, eff_pname, eff_ws, "", ""
                new_status, sanitized, standing_lease_id = _commit_request_response(eff_bg, rec, state, rid=rid, act=act, now_ts=now_ts, is_disc=False, eff_scope=eff_scope, eff_standing=eff_standing, eff_duration_hours=eff_duration_hours, eff_revisit=eff_revisit, also_standing_read_only=also_standing_read_only)
        _emit_lease_resolved(expired, eff_bg)
        if err is not None: return err  # type: ignore[return-value]
    _dismiss_lease_notice(rid, eff_bg)
    _publish_lease_resolved_sse(rid, new_status, sanitized["match_code"])
    return {"ok": True, "request": sanitized, **({"standing_lease_id": standing_lease_id} if standing_lease_id else {})}

def list_pending_and_statuses(bg_dir: Path | str | None = None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return `(pending, statuses)` under one read lock and batch-dismiss expired PENDING notices."""
    now_ts, pending, statuses, expired_rids = time.time(), [], {}, []
    with _locked_requests(bg_dir, write=False) as (doc, _, _):
        for rec in doc["requests"]:
            rid, st = str(rec.get("request_id") or ""), str(rec.get("status") or "")
            if st == "PENDING":
                if (exp := _safe_exp(rec)) > 0.0 and now_ts < exp:
                    pending.append(_sanitize_request(rec, now_ts))
                    if rid: statuses[rid] = "PENDING"
                elif rid: statuses[rid] = "EXPIRED"; expired_rids.append(rid)
            elif rid: statuses[rid] = st
    if expired_rids:
        with suppress(Exception):
            from agy_nexus import relay_bus; relay_bus.sweep_resolved_lease_notices({r["request_id"] for r in pending if r.get("request_id")}, known_statuses=statuses, bg_dir=bg_dir, now_ts=now_ts)
    pending.sort(key=lambda item: float(item.get("created_at") or 0.0), reverse=True); return pending, statuses

def list_pending_lease_requests(bg_dir: Path | str | None = None) -> list[dict[str, Any]]:
    """Return active non-expired pending remote lease approval requests."""
    return list_pending_and_statuses(bg_dir)[0]

def get_request_statuses(bg_dir: Path | str | None = None) -> dict[str, str]:
    """Return `{request_id: status}` map under read lock for lease notice sweeping."""
    now_ts = time.time()
    with _locked_requests(bg_dir, write=False) as (doc, _, _):
        return {str(r["request_id"]): ("EXPIRED" if r.get("status") == "PENDING" and not ((exp := _safe_exp(r)) > 0.0 and now_ts < exp) else str(r.get("status") or "")) for r in doc["requests"] if r.get("request_id")}

def list_lease_request_status_summary(bg_dir: Path | str | None = None, *, expired_limit: int = 3) -> dict[str, Any]:
    """Return active pending requests, recent expired requests, counts, and configured approval window."""
    now_ts, lim, pending, expired_all = time.time(), max(0, int(expired_limit)), [], []
    with _locked_requests(bg_dir, write=False) as (doc, _, _):
        for rec in doc["requests"]:
            st, exp = str(rec.get("status") or ""), _safe_exp(rec)
            if st == "PENDING" and exp > 0.0 and now_ts < exp: pending.append(_sanitize_request(rec, now_ts))
            elif st == "EXPIRED" or (st == "PENDING" and not (exp > 0.0 and now_ts < exp)): expired_all.append(_sanitize_request(rec, now_ts))
    pending.sort(key=lambda item: float(item.get("created_at") or 0.0), reverse=True)
    expired_all.sort(key=lambda item: (float(item.get("expires_at") or 0.0), float(item.get("resolved_at") or 0.0), float(item.get("created_at") or 0.0)), reverse=True)
    return {"approval_window_seconds": session_leases.get_approval_window_seconds(bg_dir), "pending": pending, "expired": expired_all[:lim], "active_count": len(pending), "expired_count": len(expired_all), "latest_expired": expired_all[0] if expired_all else None}
